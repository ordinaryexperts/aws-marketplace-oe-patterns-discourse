#!/bin/bash -eux
# Packer's execute_command invokes this as `bash <path>`, which makes the
# shebang's flags a no-op. Re-enable errexit/nounset/xtrace explicitly so
# provisioning failures abort the build instead of silently shipping a
# broken AMI. No secrets pass through this script.
set -eux

# aws-marketplace-utilities release with the shared pre/postinstall scripts
SCRIPT_VERSION=1.13.0
SCRIPT_PREINSTALL=debian_13_preinstall.sh
SCRIPT_POSTINSTALL=debian_13_postinstall.sh

# preinstall steps
curl -fO "https://raw.githubusercontent.com/ordinaryexperts/aws-marketplace-utilities/$SCRIPT_VERSION/packer_provisioning_scripts/$SCRIPT_PREINSTALL"
chmod +x "$SCRIPT_PREINSTALL"
./"$SCRIPT_PREINSTALL" --install-efs-utils
rm $SCRIPT_PREINSTALL

# aws cloudwatch
cat <<EOF > /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json
{
  "agent": {
    "metrics_collection_interval": 60,
    "run_as_user": "root",
    "logfile": "/opt/aws/amazon-cloudwatch-agent/logs/amazon-cloudwatch-agent.log"
  },
  "metrics": {
    "metrics_collected": {
      "collectd": {
        "metrics_aggregation_interval": 60
      },
      "disk": {
        "measurement": ["used_percent"],
        "metrics_collection_interval": 60,
        "resources": ["*"]
      },
      "mem": {
        "measurement": ["mem_used_percent"],
        "metrics_collection_interval": 60
      }
    },
    "append_dimensions": {
      "ImageId": "\${aws:ImageId}",
      "InstanceId": "\${aws:InstanceId}",
      "InstanceType": "\${aws:InstanceType}",
      "AutoScalingGroupName": "\${aws:AutoScalingGroupName}"
    }
  },
  "logs": {
    "logs_collected": {
      "files": {
        "collect_list": [
          {
            "file_path": "/opt/aws/amazon-cloudwatch-agent/logs/amazon-cloudwatch-agent.log",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/opt/aws/amazon-cloudwatch-agent/logs/amazon-cloudwatch-agent.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/log/dpkg.log",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/log/dpkg.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/log/apt/history.log",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/log/apt/history.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/log/cloud-init.log",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/log/cloud-init.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/log/cloud-init-output.log",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/log/cloud-init-output.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/log/auth.log",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/log/auth.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/log/syslog",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/log/syslog",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/log/amazon/ssm/amazon-ssm-agent.log",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/log/amazon/ssm/amazon-ssm-agent.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/log/amazon/ssm/errors.log",
            "log_group_name": "ASG_SYSTEM_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/log/amazon/ssm/errors.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/nginx/access.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/nginx/access.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/nginx/error.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/nginx/error.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/kern.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/kern.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/user.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/user.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/messages",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/messages",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/syslog",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/syslog",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/auth.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/auth.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/rails/sidekiq.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/rails/sidekiq.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/rails/production_errors.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/rails/production_errors.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/rails/unicorn.stderr.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/rails/unicorn.stderr.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/rails/unicorn.stdout.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/rails/unicorn.stdout.log",
            "timezone": "UTC"
          },
          {
            "file_path": "/var/discourse/shared/standalone/log/var-log/rails/production.log",
            "log_group_name": "ASG_APP_LOG_GROUP_PLACEHOLDER",
            "log_stream_name": "{instance_id}-/var/discourse/shared/standalone/log/var-log/rails/production.log",
            "timezone": "UTC"
          }
        ]
      }
    },
    "log_stream_name": "{instance_id}"
  }
}
EOF

# Docker Engine from Docker's official Debian apt repository
# https://docs.docker.com/engine/install/debian/#install-using-the-repository
export DEBIAN_FRONTEND=noninteractive
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
cat <<DOCKER_SOURCES > /etc/apt/sources.list.d/docker.sources
Types: deb
URIs: https://download.docker.com/linux/debian
Suites: $(. /etc/os-release && echo "$VERSION_CODENAME")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
DOCKER_SOURCES
apt-get update
# The discourse_docker launcher only calls the docker CLI (no compose, no
# buildx). No Recommends: they pull in docker-ce-rootless-extras (unused) and
# enlarge the AMI's vulnerability-scan surface. apparmor is installed
# explicitly because Debian's kernel enables AppArmor and dockerd needs
# apparmor_parser to load its docker-default profile.
apt-get -y install --no-install-recommends apparmor docker-ce docker-ce-cli containerd.io
if [ ! "${IN_DOCKER:-}" = true ]; then
    systemctl enable --now docker
fi

# https://github.com/discourse/discourse/blob/main/docs/INSTALL-cloud.md#5-install-discourse
git clone https://github.com/discourse/discourse_docker.git /var/discourse
cd /var/discourse
# Pin discourse_docker. Since discourse_docker 4763419 (2026-11-02) the
# launcher takes its base image from the `base_image:` line of
# templates/web.template.yml (before, a hardcoded `image=` in the launcher).
# Bootstrap uses that image, so the AMI pre-pulls exactly that tag below.
DISCOURSE_DOCKER_COMMIT=5c4749e # templates/web.template.yml base_image: discourse/base:2.0.20261218-2347
DISCOURSE_BASE_IMAGE=discourse/base:2.0.20261218-2347
git checkout "$DISCOURSE_DOCKER_COMMIT"
TEMPLATE_BASE_IMAGE=$(sed -n 's/^base_image: *//p' templates/web.template.yml)
if [ "$TEMPLATE_BASE_IMAGE" != "$DISCOURSE_BASE_IMAGE" ]; then
    echo "ERROR: discourse_docker $DISCOURSE_DOCKER_COMMIT uses base image '$TEMPLATE_BASE_IMAGE', expected '$DISCOURSE_BASE_IMAGE'"
    exit 1
fi
chmod 700 containers
# fix ELB health check: the HTTPS server block has a hostname-check rewrite
# that 301's requests whose Host header != DISCOURSE_HOSTNAME. ALB health
# checks send Host=<target-ip> which doesn't match, so /srv/status returns
# 301 and the target goes unhealthy. Insert a nested exception so /srv/status
# returns 200 even when Host doesn't match. This is a pattern-based sed
# so it survives line renumbering in future discourse_docker refactors.
sed -i '/if (\\$http_host != ${DISCOURSE_HOSTNAME})/i\        if (\\$request_uri = "/srv/status") { return 200; }' /var/discourse/templates/web.ssl.template.yml
grep -q 'request_uri = "/srv/status"' /var/discourse/templates/web.ssl.template.yml
# pre-pull the base image the pinned launcher bootstraps from
if [ ! "${IN_DOCKER:-}" = true ]; then
    docker pull "$DISCOURSE_BASE_IMAGE"
fi

# post install steps
curl -fO "https://raw.githubusercontent.com/ordinaryexperts/aws-marketplace-utilities/$SCRIPT_VERSION/packer_provisioning_scripts/$SCRIPT_POSTINSTALL"
chmod +x "$SCRIPT_POSTINSTALL"
./"$SCRIPT_POSTINSTALL"
rm $SCRIPT_POSTINSTALL
