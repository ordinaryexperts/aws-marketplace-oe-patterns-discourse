import fnmatch
import json
import re
from pathlib import Path

import aws_cdk as core
import aws_cdk.assertions as assertions
import pytest

from discourse.discourse_stack import DiscourseStack


@pytest.fixture(scope="module")
def template():
    # synthesizing the stack is slow; every test only reads the template
    app = core.App()
    stack = DiscourseStack(app, "discourse")
    return assertions.Template.from_stack(stack)


def _launch_template_resource(t):
    launch_templates = t.find_resources("AWS::EC2::LaunchTemplate")
    assert len(launch_templates) == 1
    return next(iter(launch_templates.values()))


def _launch_template_user_data_sub(t):
    launch_template = _launch_template_resource(t)
    return launch_template["Properties"]["LaunchTemplateData"]["UserData"]["Fn::Base64"]["Fn::Sub"]


def _instance_role_statements(t):
    role = t.find_resources("AWS::IAM::Role")["AsgInstanceRole"]
    return [
        statement
        for policy in role["Properties"].get("Policies", [])
        for statement in policy["PolicyDocument"]["Statement"]
    ]


def _actions(statement):
    actions = statement["Action"]
    return actions if isinstance(actions, list) else [actions]


def test_user_data_wires_discourse_db_host_from_aurora_cluster(template):
    user_data, sub_vars = _launch_template_user_data_sub(template)

    assert "DISCOURSE_DB_HOST: ${DbHost}" in user_data

    db_host = sub_vars.get("DbHost")
    assert db_host is not None, "DbHost must be a real Fn::Sub variable, not missing/blank"
    assert db_host["Fn::GetAtt"][1] == "Endpoint.Address"


def test_user_data_looks_up_redis_endpoint_at_boot(template):
    # CloudFormation releases resources that depend on a CacheCluster at
    # CONFIGURATION_COMPLETE, before the node has an endpoint, so a
    # RedisEndpoint.Address GetAtt in the user data can resolve to "" and
    # Discourse boots with an empty DISCOURSE_REDIS_HOST.
    user_data, sub_vars = _launch_template_user_data_sub(template)
    assert "describe-cache-clusters" in user_data
    assert "RedisEndpoint" not in user_data
    assert "RedisHost" not in sub_vars
    assert "RedisEndpoint" not in json.dumps(sub_vars)
    # on timeout it must fail the ASG's creation signal, not boot without Redis
    assert "--resource Asg " in user_data


def test_discourse_app_yml_uses_looked_up_redis_host(template):
    user_data, _ = _launch_template_user_data_sub(template)
    assert "DISCOURSE_REDIS_HOST: $REDIS_HOST\n" in user_data
    # the lookup must run before app.yml is written
    assert user_data.index("describe-cache-clusters") < user_data.index(
        "cat <<EOF > /var/discourse/containers/app.yml"
    )


def test_instance_role_can_describe_its_redis_cluster(template):
    statements = [
        s for s in _instance_role_statements(template)
        if "elasticache:DescribeCacheClusters" in _actions(s)
    ]
    assert len(statements) == 1
    assert statements[0]["Effect"] == "Allow"
    assert '{"Ref": "RedisCluster"}' in json.dumps(statements[0]["Resource"])


def test_asg_creation_policy_covers_redis_wait(template):
    # 30 minutes for the Discourse bootstrap plus up to 5 minutes waiting for Redis
    asg = template.find_resources("AWS::AutoScaling::AutoScalingGroup")["Asg"]
    assert asg["CreationPolicy"]["ResourceSignal"]["Timeout"] == "PT35M"


def test_launch_template_depends_on_db_and_redis_completing_first(template):
    launch_template = _launch_template_resource(template)

    depends_on = launch_template.get("DependsOn", [])
    if isinstance(depends_on, str):
        depends_on = [depends_on]

    assert "DbPrimaryInstance" in depends_on, (
        "AsgLaunchTemplate must explicitly DependsOn DbPrimaryInstance, or CloudFormation "
        "can create the launch template (baking in UserData) before the DB is ready, "
        "relying only on implicit Fn::Sub/GetAtt dependency inference which is not reliable"
    )
    # Not sufficient on its own for Redis: CloudFormation releases dependents of
    # a CacheCluster before it has an endpoint. The boot-time lookup covers that.
    assert "RedisCluster" in depends_on


# --- credential leak into CloudWatch Logs (fixed in 1.5.2) ---
#
# `./launcher start` runs `set -x` before its `docker run`, which prints every
# app.yml env entry (DB password, S3 keys, SMTP credentials). User data output
# lands in /var/log/cloud-init-output.log, which the CloudWatch agent ships to
# the system log group.

LAUNCHER_START_LOG = "/var/log/discourse-launcher-start.log"
PACKER_APPINSTALL = Path(__file__).resolve().parents[3] / "packer" / "debian_13_appinstall.sh"


def _cloudwatch_agent_file_paths():
    script = PACKER_APPINSTALL.read_text()
    config = re.search(
        r"cat <<EOF > /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json\n(.*?)\nEOF\n",
        script,
        re.S,
    ).group(1)
    config = json.loads(config.replace("\\$", "$"))
    return [f["file_path"] for f in config["logs"]["logs_collected"]["files"]["collect_list"]]


def test_launcher_start_output_goes_to_local_log_not_cloud_init_output(template):
    user_data, _ = _launch_template_user_data_sub(template)
    assert f"LAUNCHER_START_LOG={LAUNCHER_START_LOG}\n" in user_data
    launcher_start_lines = [
        line for line in user_data.splitlines()
        if "launcher start" in line and not line.lstrip().startswith("#") and not line.lstrip().startswith("echo ")
    ]
    # both stdout and stderr (the `set -x` trace) must be redirected
    assert launcher_start_lines == ['./launcher start app >> "$LAUNCHER_START_LOG" 2>&1']


def test_launcher_start_log_is_root_only_before_launcher_runs(template):
    user_data, _ = _launch_template_user_data_sub(template)
    start = user_data.index('./launcher start app >> "$LAUNCHER_START_LOG"')
    for setup in (
        '(umask 077; touch "$LAUNCHER_START_LOG")',
        'chown root:root "$LAUNCHER_START_LOG"',
        'chmod 600 "$LAUNCHER_START_LOG"',
    ):
        assert user_data.index(setup) < start, setup


def test_cfn_signal_uses_launcher_start_exit_code(template):
    user_data, _ = _launch_template_user_data_sub(template)
    assert './launcher start app >> "$LAUNCHER_START_LOG" 2>&1\nsuccess=$?\n' in user_data
    assert "cfn-signal --exit-code $success --stack ${AWS::StackName} --resource Asg" in user_data


def test_launcher_start_log_is_not_shipped_to_cloudwatch():
    paths = _cloudwatch_agent_file_paths()
    assert "/var/log/cloud-init-output.log" in paths  # sanity: the parse found the real list
    for path in paths:
        assert not fnmatch.fnmatch(LAUNCHER_START_LOG, path), path


def test_secret_files_are_root_only(template):
    user_data, _ = _launch_template_user_data_sub(template)
    assert "chmod 700 /opt/oe/patterns\n" in user_data
    for name in ("db-secret.json", "instance-secret.json"):
        write = user_data.index(f"| jq -r > /opt/oe/patterns/{name}")
        umask = user_data.rindex("umask 077", 0, write)
        # the umask must be in the same subshell, not before an earlier file
        assert "\n)\n" not in user_data[umask:write], name
        assert f"chmod 600 /opt/oe/patterns/{name}\n" in user_data


def test_app_yml_is_root_only(template):
    user_data, _ = _launch_template_user_data_sub(template)
    write = user_data.index("cat <<EOF > /var/discourse/containers/app.yml")
    assert user_data.rindex("umask 077", 0, write) > user_data.index("instance-secret.json")
    chmod = user_data.index("chmod 600 /var/discourse/containers/app.yml\n")
    # after the plugin step's `mv temp.yml app.yml`, which replaces the file
    assert chmod > user_data.index("mv temp.yml app.yml")
    assert chmod < user_data.index("./launcher bootstrap app")


def test_app_yml_secret_values_are_yaml_safe_json_strings(template):
    # a secret that parses as a YAML mapping sends the launcher down its
    # "YAML syntax error" path, which echoes every env entry
    user_data, _ = _launch_template_user_data_sub(template)
    for var, key, secret_file in (
        ("DB_PASSWORD", "password", "db-secret.json"),
        ("DB_USERNAME", "username", "db-secret.json"),
        ("DISCOURSE_SMTP_USER_NAME", "access_key_id", "instance-secret.json"),
        ("DISCOURSE_SMTP_PASSWORD", "smtp_password", "instance-secret.json"),
        ("ACCESS_KEY_ID", "access_key_id", "instance-secret.json"),
        ("SECRET_ACCESS_KEY", "secret_access_key", "instance-secret.json"),
    ):
        assert f"export {var}=$(jq .{key} /opt/oe/patterns/{secret_file})\n" in user_data
    for entry in (
        "DISCOURSE_DB_USERNAME: $DB_USERNAME\n",
        "DISCOURSE_DB_PASSWORD: $DB_PASSWORD\n",
        "DISCOURSE_S3_ACCESS_KEY_ID: $ACCESS_KEY_ID\n",
        "DISCOURSE_S3_SECRET_ACCESS_KEY: $SECRET_ACCESS_KEY\n",
        "DISCOURSE_SMTP_USER_NAME: $DISCOURSE_SMTP_USER_NAME\n",
        "DISCOURSE_SMTP_PASSWORD: $DISCOURSE_SMTP_PASSWORD\n",
    ):
        assert entry in user_data


def test_system_log_group_keeps_events_90_days(template):
    # the system log group holds cloud-init output; cdk-common 4.9.0 cut its
    # retention from 731 to 90 days. The app log group stays at 731.
    log_groups = template.find_resources("AWS::Logs::LogGroup")
    assert log_groups["AsgSystemLogGroup"]["Properties"]["RetentionInDays"] == 90
    assert log_groups["AsgAppLogGroup"]["Properties"]["RetentionInDays"] == 731


# --- Debian 13 AMI (1.6.0) ---

PACKER_DIR = Path(__file__).resolve().parents[3] / "packer"


def _ami_builder():
    return json.loads((PACKER_DIR / "ami.json").read_text())["builders"][0]


def test_ami_builds_from_official_debian_13_image():
    builder = _ami_builder()
    assert builder["source_ami_filter"]["owners"] == ["136693071363"]
    assert builder["source_ami_filter"]["filters"]["name"] == "debian-13-amd64-*"
    assert builder["ssh_username"] == "admin"


def test_ami_root_volume_is_debian_root_device_and_at_least_40gb():
    (mapping,) = _ami_builder()["launch_block_device_mappings"]
    # Debian's AMIs use /dev/xvda as the root device; mapping /dev/sda1 would
    # add a second, unused volume and leave the root disk at its 8GB default.
    assert mapping["device_name"] == "/dev/xvda"
    assert mapping["volume_size"] >= 40


def test_ami_provisions_with_debian_scripts_from_utilities_1_13_0():
    ami = json.loads((PACKER_DIR / "ami.json").read_text())
    assert ami["provisioners"][0]["script"] == "./packer/debian_13_appinstall.sh"
    script = PACKER_APPINSTALL.read_text()
    assert re.search(r"^set -eux$", script, re.M)
    assert re.search(r"^SCRIPT_VERSION=1\.13\.0$", script, re.M)
    assert "SCRIPT_PREINSTALL=debian_13_preinstall.sh" in script
    assert "SCRIPT_POSTINSTALL=debian_13_postinstall.sh" in script
    assert "--install-efs-utils" in script
    # -f: a 404 page must fail the build, not be saved and executed
    assert script.count('curl -fO "https://raw.githubusercontent.com/ordinaryexperts/aws-marketplace-utilities/') == 2


def test_docker_comes_from_dockers_debian_repository():
    script = PACKER_APPINSTALL.read_text()
    assert "URIs: https://download.docker.com/linux/debian" in script
    assert "download.docker.com/linux/ubuntu" not in script
    assert "get.docker.com" not in script
    assert "docker-ce docker-ce-cli containerd.io" in script


def test_prepulled_base_image_is_the_one_the_pinned_launcher_bootstraps():
    script = PACKER_APPINSTALL.read_text()
    image = re.search(r"^DISCOURSE_BASE_IMAGE=(discourse/base:\S+)$", script, re.M).group(1)
    assert re.search(r"^DISCOURSE_DOCKER_COMMIT=[0-9a-f]{7,40}\b", script, re.M)
    assert 'git checkout "$DISCOURSE_DOCKER_COMMIT"' in script
    # the build fails if the pinned commit's web.template.yml names another image
    assert "TEMPLATE_BASE_IMAGE=$(sed -n 's/^base_image: *//p' templates/web.template.yml)" in script
    assert '"$TEMPLATE_BASE_IMAGE" != "$DISCOURSE_BASE_IMAGE"' in script
    assert 'docker pull "$DISCOURSE_BASE_IMAGE"' in script
    assert image == "discourse/base:2.0.20261218-2347"


def test_discourse_is_pinned_to_the_v2026_7_esr_patch(template):
    user_data, _ = _launch_template_user_data_sub(template)
    assert re.search(r"^  version: v2026\.7\.8$", user_data, re.M)
