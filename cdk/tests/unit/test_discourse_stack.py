import json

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
