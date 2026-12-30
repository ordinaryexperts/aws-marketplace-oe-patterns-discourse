# Unreleased

* Boot now fails (signals CloudFormation FAILURE) when EFS can't be mounted on `/mnt/efs` (retried for up to 5 minutes), when `./launcher bootstrap app` fails, or when the database or SES secret is missing or empty. Before, a failed EFS mount left `/var/discourse/shared` on the instance's root volume, and the boot went on to `launcher start` after a failed bootstrap.

# 1.6.0

* Base image is now Debian 13 (trixie) instead of Ubuntu 24.04: Debian provides free security updates for its full package set, where Ubuntu LTS puts many fixes behind Ubuntu Pro. Discourse itself runs in the upstream `discourse/base` container, so the forum is unaffected by the host OS
* The default SSH user is now `admin` (was `ubuntu`). Update any SSH scripts or key-pair access that log in as `ubuntu`; Session Manager access is unchanged
* Docker Engine is now installed from Docker's official Debian apt repository (`docker-ce`, `docker-ce-cli`, `containerd.io`; the unused Compose and Buildx plugins are no longer installed)
* Upgrade Discourse to v2026.7.8 (was v2026.7.7), the latest patch of the v2026.7 extended-support release (ESR), supported until 2027-03-30. It is a security release with about 90 backported fixes. The pattern stays on the ESR line: v2026.12 is a regular monthly release that reaches end of life on 2027-02-23, before v2026.7, and the next ESR, v2027.1, is due 2027-01-26
  * Discourse now uses libvips as its only image processor, and no longer processes HEIC/HEIF images on the server
  * Updating the stack creates a new Auto Scaling group whose instance builds the new Discourse container (`./launcher bootstrap app`, about 20-30 minutes) and runs the database migrations, while the old instance keeps serving the site. CloudFormation removes the old group once the new instance is up. The database migrations can't be undone by a rollback, so take an Aurora snapshot (or a Discourse backup) before you update
* discourse_docker is pinned to 5c4749e with base image `discourse/base:2.0.20261218-2347` (was `2.0.20260726-0220`). The new base image runs Node 26 and no longer includes ImageMagick or libheif. If you install third-party plugins through `PluginCommandsList`, check that they don't call ImageMagick (`convert`/`magick`) before you update
* Upgrade oe-patterns-cdk-common 4.9.0 -> 4.11.0 (no change to this stack's resources)
* Shared provisioning scripts 1.12.0 -> 1.13.0
* Bump versioned AMI parameter to `AsgAmiIdv160`

# 1.5.2

* Security fix: credentials were written to CloudWatch Logs. On first boot the instance ran `./launcher start app`, which prints its full `docker run` command line (the upstream launcher runs `set -x` first), including every environment entry in `app.yml`. That put these values in plain text in `/var/log/cloud-init-output.log`, which the CloudWatch agent ships to the stack's system log group (`<stack>-AsgSystemLogGroup-*`, log streams named `<instance-id>-/var/log/cloud-init-output.log`, kept for 2 years before this release and retained after stack deletion):
  * `DISCOURSE_DB_PASSWORD`: the Aurora PostgreSQL master password
  * `DISCOURSE_S3_ACCESS_KEY_ID` / `DISCOURSE_S3_SECRET_ACCESS_KEY` and `DISCOURSE_SMTP_USER_NAME` / `DISCOURSE_SMTP_PASSWORD`: the stack's instance IAM user access key (S3 assets bucket and SES sending) and its SES SMTP password
  Every stack launched from earlier versions of this template is affected. Anyone who can read that log group could read these values. See "Remediation for existing deployments" below.
* The output of `./launcher start app` now goes to `/var/log/discourse-launcher-start.log` on the instance (mode 0600, owned by root, not shipped to CloudWatch Logs). `cloud-init-output.log` gets a one-line status with the launcher's exit code. The `./launcher bootstrap app` output still goes to `cloud-init-output.log`; it contains no credential values (checked on a test deployment).
* The secret values are now written to `app.yml` as quoted strings, so a value can no longer break the YAML. Before, a value that parsed as a YAML mapping (possible with a custom `DbSecretArn` password) sent the launcher down its "YAML syntax error" path, which prints every environment entry.
* `/opt/oe/patterns/db-secret.json` and `/opt/oe/patterns/instance-secret.json` were readable by every local user (mode 0644). They are now mode 0600 in a mode 0700 directory, and `/var/discourse/containers/app.yml` is now mode 0600 (it could be left 0644 when `PluginCommandsList` was set; its directory was already root-only).
* Upgrade oe-patterns-cdk-common 4.8.0 -> 4.9.0: the system log group (`<stack>-AsgSystemLogGroup-*`, which holds `cloud-init-output.log`, syslog and auth.log) now keeps events for 90 days instead of 2 years. On stack update the retention changes in place, and CloudWatch Logs then deletes events older than 90 days. This shortens how long the leaked `cloud-init-output.log` lines from earlier deployments stay in the log group, but you should still delete those streams now (step 4 below). The app log group still keeps events for 2 years.
* AMI: aws-marketplace-utilities provisioning scripts 1.10.3 -> 1.12.0 (full-upgrade picks up the current Ubuntu kernel, and superseded kernels are purged from the image).
* Bump versioned AMI parameter to `AsgAmiIdv152`

## Remediation for existing deployments

Do all of these steps for every stack launched from version 1.5.1 or earlier. Updating the template alone does not remove the values that are already in CloudWatch Logs, and it does not change the leaked credentials.

Set these first. If you passed your own `DbSecretArn` parameter, set `DB_SECRET` to that ARN instead.

```
STACK=<your stack name>
DB_CLUSTER=$(aws cloudformation describe-stack-resource --stack-name "$STACK" --logical-resource-id DbCluster --query StackResourceDetail.PhysicalResourceId --output text)
DB_SECRET=$(aws cloudformation describe-stack-resource --stack-name "$STACK" --logical-resource-id DbSecret --query StackResourceDetail.PhysicalResourceId --output text)
LOG_GROUP=$(aws cloudformation describe-stack-resource --stack-name "$STACK" --logical-resource-id AsgSystemLogGroup --query StackResourceDetail.PhysicalResourceId --output text)
```

1. Plan a maintenance window. Step 2 makes the running instance unable to open new database connections until the replacement instance from step 3 is in service (about 20-30 minutes while Discourse bootstraps).
2. Change the database password, in Aurora and in the secret the instance reads:
   ```
   NEW_DB_PASSWORD=$(aws secretsmanager get-random-password --exclude-punctuation --password-length 32 --query RandomPassword --output text)
   aws rds modify-db-cluster --db-cluster-identifier "$DB_CLUSTER" --master-user-password "$NEW_DB_PASSWORD" --apply-immediately
   aws secretsmanager put-secret-value --secret-id "$DB_SECRET" --secret-string "$(aws secretsmanager get-secret-value --secret-id "$DB_SECRET" --query SecretString --output text | jq -c --arg p "$NEW_DB_PASSWORD" '.password = $p')"
   unset NEW_DB_PASSWORD
   ```
   The template reads the master password from this secret, so the database and the secret stay in step for later stack updates.
3. Update the stack to the 1.5.2 template and, in the same update, increase `SesInstanceUserAccessKeySerial` by 1 (for example 1 -> 2). This creates a new IAM access key and SMTP password for the instance user, stores them in the `<stack>/instance/credentials` secret, and replaces the instance; the new instance reads the new database password and the new keys. CloudFormation deletes the old access key when the update finishes.
4. After the update completes and the site is up, delete the `cloud-init-output.log` streams written by the old instances (the new instance's stream has no credentials; deleting it too only removes boot output):
   ```
   aws logs describe-log-streams --log-group-name "$LOG_GROUP" --query "logStreams[?ends_with(logStreamName, '-/var/log/cloud-init-output.log')].logStreamName" --output text | tr '\t' '\n' | while read -r s; do [ -n "$s" ] && aws logs delete-log-stream --log-group-name "$LOG_GROUP" --log-stream-name "$s"; done
   ```
   The system log group is retained when a stack is deleted. If you deleted earlier stacks, find their `<stack>-AsgSystemLogGroup-*` log groups and delete those streams (or the whole log group) too. Also remove any copies made from this log group: subscription filter destinations, S3 exports, or a SIEM.
5. Optionally, review CloudTrail for use of the old access key ID outside your instance (S3 and SES calls from unexpected source IPs).

# 1.5.1

* Fix: a new stack could intermittently fail on first boot (Discourse could not reach Redis, so `./launcher bootstrap app` failed and the site returned HTTP 502, or the stack rolled back). The Redis address was sometimes passed to the instance before the Redis cluster had one. The instance now looks up the Redis endpoint when it boots and waits up to 5 minutes for the cluster to be available.
* The instance role can now read its own Redis cluster's details (`elasticache:DescribeCacheClusters`, scoped to that cluster).
* The Auto Scaling group's signal timeout is now 35 minutes (was 30) to cover the Redis wait.
* Upgrade oe-patterns-cdk-common 4.7.0 -> 4.8.0
* Bump versioned AMI parameter to `AsgAmiIdv151`

# 1.5.0

* Upgrade Discourse to v2026.7.7 (was v2026.7.0), the latest patch of the v2026.7 extended-support release (supported until 2027-03-30). `discourse/base:2.0.20260726-0220` is unchanged.
* Upgrade oe-patterns-cdk-common 4.5.2 -> 4.7.0: Aurora PostgreSQL 15.13 -> 15.19 (15.13 reaches end of standard support 2026-12-31). The stack update upgrades the cluster in place; the database is offline for a few minutes, so run it in a maintenance window.
* devenv 2.8.6 -> 2.8.7
* Bump versioned AMI parameter to `AsgAmiIdv150`
* Update `test/integration/config.yaml` `expected_version` to `2026.7.7`
* Flatten Marketplace pricing to $0.02/hr across all instance dimensions

# 1.4.2

* Upgrade Discourse to v2026.7.0 (was v2026.6.0)
* Upgrade discourse_docker pin to commit `8e01602` (`discourse/base:2.0.20260726-0220`, up from `2.0.20260706-0040`)
* Bump versioned AMI parameter to `AsgAmiIdv142`
* Fix stale `AsgAmiIdv140` parameter name left in the `Makefile` `deploy` target after the 1.4.1 release (template's actual parameter had already moved to `AsgAmiIdv141`, so `make deploy` was passing a parameter the template didn't define)
* Update `test/integration/config.yaml` `expected_version` to `2026.7.0`

# 1.4.1

* Fix a residual deploy-order race where the ASG launch template could still bake in an empty `DISCOURSE_REDIS_HOST` (and, less reliably, `DISCOURSE_DB_HOST`) even after the 1.4.0 fix. `DbHost`/`RedisHost` were correctly wired as `Fn::GetAtt` references in the `Fn::Sub` variable map, but nothing forced CloudFormation to wait for `RedisCluster`/`DbPrimaryInstance` to finish before creating `AsgLaunchTemplate` itself - the existing explicit dependency (`asg.asg.node.add_dependency(db.db_primary_instance)`) was attached to the Auto Scaling Group, not the launch template, so it couldn't prevent `UserData` from being frozen with a blank Redis host while ElastiCache was still provisioning. Confirmed via a live redeploy: `AsgLaunchTemplate` reached `CREATE_COMPLETE` 56 seconds before `RedisCluster` did, reproducing the same `Redis::CannotConnectError` / `pull access denied for local_discourse/app` failure as before. Fixed by moving the explicit dependency onto `asg.ec2_launch_template` and adding the missing Redis leg, so CloudFormation cannot create the launch template until both the DB and Redis are fully ready, regardless of which one provisions slower on a given deploy.

# 1.4.0

* Fix a deploy-order race condition where the ASG launch template could bake in an empty `DISCOURSE_REDIS_HOST` (and, less reliably, `DISCOURSE_DB_HOST`): both were resolved via raw `${RedisCluster.RedisEndpoint.Address}` / `${DbCluster.Endpoint.Address}` text in `user_data.sh`, which CDK's dependency graph can't see into, so CloudFormation could create the launch template before those resources finished. Discourse then tried to reach Redis on `127.0.0.1:6379`, `bundle exec rake db:migrate` failed during `./launcher bootstrap app`, and the app never came up (ALB returned 502 on every endpoint). Fixed by passing `DbHost`/`RedisHost` through `user_data_variables` as genuine CDK attribute references, which CloudFormation's `Fn::Sub` variable map reliably depends on.
* Fix `test/integration/config.yaml`'s `expected_version` (was hardcoded to the old pinned Discourse version, so `test_about_api` would fail after any version bump)
* Fix `docker-compose.yml` missing `TEST_BASE_URL`/`TEST_STACK_NAME` in the `environment:` passthrough list, so the override mechanism documented in `test/integration/README.md` silently did nothing
* Upgrade Discourse to v2026.6.0 (was v2026.4.0)
* Upgrade discourse_docker pin to commit `472e9ce` (`discourse/base:2.0.20260706-0040`, up from `2.0.20260209-1300`; new base image includes both PG15 and PG18 clients)
* Upgrade OE devenv to 2.8.4 -> 2.8.6 (bundled Node.js runtime 20 -> 22 LTS, fixes JSII EOL warnings)
* Upgrade aws-marketplace-utilities script pin (packer preinstall + common.mk) to 1.10.3 (was 1.9.1) - picks up an EFS-utils AMI build reliability fix (previously `build-deb.sh` could silently fail to produce mount.efs without erroring the build)
* Upgrade oe-patterns-cdk-common to 4.5.1 (was 4.5.0) - additive-only Secret construct params, no behavior change for this stack
* Bump versioned AMI parameter to `AsgAmiIdv140`

# 1.3.0

* Upgrade Discourse to v2026.4.0 (was v2026.3.0)
* Upgrade discourse_docker pin to commit `e295aff` (same `discourse/base:2.0.20260209-1300` image; picks up "Clear stuck web upgrade flags after a full rebuild" fix)
* Upgrade OE devenv to 2.8.4 (fixes missing `pytest`/`playwright` in `:2.8.3` container)
* Bump versioned AMI parameter to `AsgAmiIdv130`
* Add integration test suite (`test/integration/`) - health, infrastructure, and UI smoke tests via pytest + Playwright

# 1.2.0

* Upgrade Discourse to v2026.3.0
* Upgrade Ubuntu to 24.04
* Upgrade to OE CDK library 4.5.0
  * Upgrade Aurora PostgreSQL to 15.13 (was 15.4) *causes downtime during upgrade*
  * Upgrade ElastiCache Redis to 7.0 (was 6.2)
* Upgrade CDK to 2.225.0
* Upgrade OE devenv to 2.8.3
* Introduce versioned AMI parameter (AsgAmiIdv120)
* Switch to AWS Marketplace Catalog API workflow (replaces PLF)
* Remove bundled discourse-math and discourse-cakeday plugins (now in Discourse core)

# 1.1.0

* Upgrade Discourse to v3.4.2
* Add TaskCat tests
* Upgrade to OE CDK library 4.2.4

# 1.0.1

* Adding link to Marketplace product

# 1.0.0

* Initial development
* Updated README.md
* Plugin support
* Pin to v3.2.2
