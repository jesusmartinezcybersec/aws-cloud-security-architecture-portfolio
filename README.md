# AWS Cloud & Security Architecture Portfolio

This portfolio follows eight hands-on AWS labs from design requirement through validation and teardown. It is written for security architects reviewing design decisions and for engineers preparing for the AWS Certified Solutions Architect – Associate exam. Each case study explains how traffic or data moves, which controls enforce the design, what was tested, and what a production workload would require.

## Lab index

| Lab | Case study | Review status |
| --- | --- | --- |
| 1 | [Secure VPC with public and private EC2](labs/01-secure-vpc/README.md) | Implementation notes reviewed. Public subnet route-table detail remains open. |
| 2 | [Least-privilege S3 access from EC2](labs/02-iam-least-privilege/README.md) | First-run routing incident documented. IAM and S3 test outcomes await confirmation. |
| 3 | [Security groups and network ACLs on an SSH connection](labs/03-security-groups-vs-network-acls/README.md) | Six SSH tests trace two timeouts to a blocked reply and a higher-priority inbound deny. |
| 4 | [A multi-AZ web tier behind an Application Load Balancer](labs/04-multi-az-web-tier/README.md) | Instance replacement restored two healthy targets. A brief 503 occurred during recovery. CPU-driven scale-out was not observed. |
| 5 | [Protecting and replicating private documents in Amazon S3](labs/05-encrypted-s3-replication/README.md) | Reconstructed session notes record a completed encrypted replica and inspection of its destination key. |
| 6 | [Keeping a private PostgreSQL order database available and recoverable](labs/06-private-rds-postgresql/README.md) | A controlled failover moved the writer, two restores returned the expected orders, and a separate replica returned a committed test row. |
| 7 | [Keeping inventory moving when payment processing stops](labs/07-event-driven-order-processing/README.md) | Inventory continued while five payment messages waited. Failed payment messages were redriven after a code fix. |
| 8 | [Securing a serverless order API from request to database](labs/08-serverless-order-api/README.md) | An unsigned request was rejected at the gateway. Two controlled denial and recovery sequences are visible in the application logs. |

## How to read a case study

I completed resource teardown for all eight labs. Each case study describes the cleanup steps documented for that build.

The implementation narrative follows the lab owner's records. Validation sections distinguish reported results from retained supporting artifacts. Design alternatives and production improvements describe prospective changes. AWS references explain service behavior.

The [case study template](templates/lab-case-study.md) sets the documentation standard for subsequent labs. Each reviewed lab gets a numbered directory under `labs/`, a GitHub-rendered Mermaid diagram, and an entry in the index. Include only redacted evidence approved for publication.
