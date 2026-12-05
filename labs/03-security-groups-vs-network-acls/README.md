# Security groups and network ACLs on an SSH connection

[Portfolio index](../../README.md)

## Business requirements

My Mac could open an SSH session to an EC2 instance. Then I removed one **outbound** rule from the subnet's network access control list (ACL). The next connection timed out, even though the instance still allowed inbound SSH. Restoring the rule brought access back.

I then produced the same timeout by changing an **inbound** rule. The first change blocked the server's reply. The second blocked the client's request. A timeout looked identical from my terminal in both cases. To tell them apart, I needed a known working configuration and a record of exactly what I had changed.

## Architecture and implementation

I used a dedicated VPC, one public subnet in one Availability Zone, and one Amazon Linux EC2 instance with a public IPv4 address. The subnet used a route table with an active IPv4 default route to the VPC's internet gateway. I first connected with the subnet's original ACL in place. That successful session gave me a baseline for the ACL tests. [AWS subnet route tables](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-route-tables.html)

[![The request reaches port 22 through the internet gateway, subnet ACL and security group. Replies pass the stateful security group and require an outbound ACL allow to the client port.](ssh-path.svg)](ssh-path.svg)

<details>
<summary>View the detailed Mermaid flow</summary>

```mermaid
sequenceDiagram
    participant Mac as Administrator's Mac
    participant ACL as Public subnet ACL
    participant SG as EC2 security group
    participant EC2 as SSH server
    Mac->>ACL: Via internet gateway, destination TCP 22
    ACL->>SG: Inbound rule 100 allows request
    SG->>EC2: Administrator source allowed on TCP 22
    EC2-->>SG: Reply to client's temporary port
    SG-->>ACL: Reply belongs to tracked connection
    ACL-->>Mac: Outbound rule 100 allows reply via gateway
```

</details>

## Security controls

The Mac chose a temporary source port when it opened SSH. Suppose it chose **52000**, an illustrative value. The request went from Mac port 52000 to EC2 port 22. On the reply, EC2 sent from port 22 **to Mac port 52000**. That last number is the destination port the outbound ACL rule had to match.

| Control | Working configuration | Reason for the choice |
| --- | --- | --- |
| Security group on the instance's network interface | Inbound TCP 22 from the administrator's public IPv4 address (`/32`). Outbound traffic was open for the lab. | Restrict who can start SSH. The security group tracks permitted connections and allows their replies. Open outbound access also permits the instance to initiate traffic. |
| Inbound subnet ACL | Rule 100 allowed TCP destination port 22 from the same `/32`. | Admit the request at the subnet boundary. |
| Outbound subnet ACL | Rule 100 allowed TCP destination ports `1024–65535` to the same `/32`. | Allow replies to the client's temporary port. The lab used a broad port range and narrowed the destination to one address. Client port ranges vary by operating system. |

I entered both ACL rules before associating the custom ACL with the subnet. A new custom ACL starts with a deny fallback in each direction. Inbound and outbound rules have independent number sequences, so both allows could use rule 100. [AWS custom ACLs and ephemeral ports](https://docs.aws.amazon.com/vpc/latest/userguide/custom-network-acl.html) · [EC2 security group connection tracking](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/security-group-connection-tracking.html)

## Validation and troubleshooting

### Six tests, two failure modes

Each row describes a fresh SSH connection. Retesting from a new session kept the question consistent across configurations. Each test asked whether the administrator could establish a connection.

| Test | Configuration | Recorded result |
| --- | --- | --- |
| 1 · Baseline | Original subnet ACL and source-restricted SSH security group | Connected |
| 2 · Custom ACL | Associated the custom ACL with both rule 100 allows in place | Connected |
| 3 · Interrupt the reply | Removed outbound allow 100 and kept inbound allow 100 | Timed out |
| 4 · Restore the reply | Reinstated outbound allow 100 | Connected |
| 5 · Interrupt the request | Added inbound deny 90 for the same client and TCP 22, leaving both allows in place | Timed out |
| 6 · Restore the request | Removed inbound deny 90 | Connected |

**Why test 3 failed.** The inbound rule still admitted traffic to port 22. On the way back, the stateless ACL evaluated the reply independently. Without outbound allow 100, its deny fallback matched. Restoring that one allow made the next connection possible.

**Why test 5 failed.** Both inbound rules matched the request. AWS evaluates ACL rules from the lowest number upward and stops at the first match. Deny 90 therefore took effect before allow 100. If their order were reversed, the matching allow would take effect first. [AWS network ACL evaluation](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-network-acls.html)

The *Lab 3 Replication Guide* records the six client outcomes in its “Observed outcomes and troubleshooting notes” table. The rule changes and successful reversals support these diagnoses. The port example and sequence diagram illustrate the traffic path. The supplied evidence is a written test record.

### What complicated the diagnosis

I initially removed an outbound **security group** rule while intending to change the **network ACL**. I restored it, removed the intended ACL allow, and retried. The distinction mattered because only one of those controls requires a separate rule for the reply to a tracked inbound SSH connection.

In another attempt, I used the Mac's public IP as the SSH destination. That address was correct in the inbound rules identifying the administrator. The SSH client needed the **instance's** public address as its destination. Checking which machine initiated the request would have caught the mistake before I inspected any rules.

## Trade-offs, cost, and production recommendations

For a requirement such as “this administrator may SSH to this instance,” I would use a security group scoped to that instance and the administrator's source address. For “block SSH from this address across the subnet,” I would consider a numbered ACL deny and check which existing rules it would precede. That choice affects every workload whose traffic crosses the same subnet boundary. A subnet-wide change needs a broader test than one successful login.

The lab needed one public EC2 instance for the tests. For a longer-running diagnostic environment I would budget for the instance, its volume, and the public IPv4 address, and measure the time those resources are retained. The six connectivity checks provide no billing baseline.

<details>
<summary>Two questions for an architecture review</summary>

**What if a second server shared this subnet?** The same ACL would filter its traffic at the subnet boundary. A security group attached only to the first server would have a narrower reach.

**What if EC2 initiated HTTPS to an external service?** This time EC2 would be the client. Its subnet ACL would need to allow the outbound request to destination TCP 443 and the inbound reply to EC2's temporary client port. Identify the initiator before choosing a port range.

</details>

## Teardown and reflection

I completed teardown. The lab guide covers terminating the instance, checking its root volume and public address, restoring the subnet's default ACL association, and removing the custom networking resources and VPC.

If I repeated this lab, I would save a redacted snapshot of the active rule set beside each fresh SSH result. I would record the control, direction, source, and destination port before making the next change. Two timeout messages look the same in a transcript. Paired with the rule changes and recovery tests, they tell another engineer which direction to investigate.

## Artifact provenance

The replication guide records the six SSH outcomes. The port example illustrates the return path. The SVG and Mermaid views reconstruct the documented design. Service artwork is embedded unchanged. [AWS Architecture Icons, CC BY-ND 2.0](https://github.com/awslabs/aws-icons-for-plantuml/blob/e26e2c05daf8b6bc4c764669fc2be04c314ccb8c/LICENSE)
