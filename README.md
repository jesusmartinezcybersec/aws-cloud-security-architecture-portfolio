# AWS Cloud Security Architecture Portfolio

I design and test security controls for AWS workloads. These eight hands-on case studies follow a request from its caller to its destination, change one part of the design, and use the resulting evidence to explain what failed or recovered. The work spans network isolation, workload identity, encrypted recovery, and application authorization.

## Featured projects

- **Trace a denial across identity boundaries.** An unsigned order lookup stopped at API Gateway. A signed lookup reached Lambda and failed under its database role. Follow two denial-and-retest sequences in 38 sanitized application events. [Serverless order API](labs/08-serverless-order-api/README.md)
- **Diagnose two identical SSH timeouts.** Six controlled connections distinguish a blocked reply from an earlier inbound deny. Each reversal tests the diagnosis against a working baseline. [Subnet ACLs and security groups](labs/03-security-groups-vs-network-acls/README.md)
- **Recover payment processing while inventory stays online.** Pausing a consumer and injecting a handler exception put work in different queues. The alarm, backlog capture, and repeated order IDs show what an operator can establish before replay. [Event-driven order processing](labs/07-event-driven-order-processing/README.md)

## Architecture competency matrix

| Competency | Architecture decision | Where to inspect the reasoning |
| --- | --- | --- |
| Network isolation | Separate administrative ingress, private workloads, and outbound dependencies. | [Subnet routing and NAT](labs/01-secure-vpc/README.md) · [Stateful and stateless filtering](labs/03-security-groups-vs-network-acls/README.md) |
| Workload identity | Assign permissions to the principal making the request and constrain the target resource. | [EC2 instance role](labs/02-iam-least-privilege/README.md) · [API caller and execution role](labs/08-serverless-order-api/README.md) |
| Availability | Evaluate recovery from the client's perspective as well as the service control plane. | [Web fleet replacement](labs/04-multi-az-web-tier/README.md) · [Database writer failover](labs/06-private-rds-postgresql/README.md) |
| Data protection and recovery | Select a recovery point, protect regional keys, and verify the recovered data. | [Encrypted S3 replication](labs/05-encrypted-s3-replication/README.md) · [Snapshot and point-in-time restores](labs/06-private-rds-postgresql/README.md) |
| Detection and response | Correlate queue depth, application logs, and user-visible errors with the failed component. | [Backlog and dead-letter recovery](labs/07-event-driven-order-processing/README.md) · [Gateway errors and database denials](labs/08-serverless-order-api/README.md) |
| Cost and capacity | Weigh another running resource against an availability or throughput requirement. | [Zonal egress](labs/01-secure-vpc/README.md) · [Scaling signals](labs/04-multi-az-web-tier/README.md) · [Reporting replica](labs/06-private-rds-postgresql/README.md) |

## All eight case studies

| Lab | Project | Finding |
| --- | --- | --- |
| 1 | [Private EC2 connectivity](labs/01-secure-vpc/README.md) | Associating the private subnet with its intended route table restored outbound access. |
| 2 | [Least-privilege S3 access](labs/02-iam-least-privilege/README.md) | A blackhole route explained the initial timeout. The role's S3 test outcomes remain unconfirmed. |
| 3 | [Security groups and network ACLs](labs/03-security-groups-vs-network-acls/README.md) | Removing an outbound allow and inserting a higher-priority inbound deny produced the same symptom. |
| 4 | [Multi-AZ web tier](labs/04-multi-az-web-tier/README.md) | Auto Scaling replaced a target. A client saw a brief 503. The CPU test did not trigger scale-out. |
| 5 | [Encrypted S3 replication](labs/05-encrypted-s3-replication/README.md) | The replica reached Oregon under its destination key. Reading it as a recovery principal remains untested. |
| 6 | [Private PostgreSQL recovery](labs/06-private-rds-postgresql/README.md) | Two restores returned different expected order sets. A separate replica returned a committed writer row. |
| 7 | [Event-driven order processing](labs/07-event-driven-order-processing/README.md) | Five payments waited while inventory continued. Repeated handler failures required a code fix and replay. |
| 8 | [Serverless order authorization](labs/08-serverless-order-api/README.md) | Application events traced a signed request to its table-access denial and a later successful read. |

## How to read the evidence

Each study identifies the implementation record behind its conclusions. Screenshots preserve selected observations. Sanitized exports preserve events while replacing infrastructure identifiers. Policy examples and diagrams reconstruct documented settings. Production recommendations describe what I would change or test next. I completed teardown for all eight labs.

Future architecture projects can use the same structure with their own implementation record, configuration provenance, validation, and operating limits. [Case study template](templates/lab-case-study.md)
