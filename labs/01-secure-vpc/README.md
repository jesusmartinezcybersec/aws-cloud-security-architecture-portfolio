# Secure VPC with public and private EC2

[Portfolio index](../../README.md)

## Business requirements

I built a private EC2 workload with two requirements. An administrator needed SSH access, and the instance needed outbound internet access for tasks such as fetching updates. The workload itself had no public IPv4 address. I used a jump host for administration and a public NAT gateway for outbound traffic.

The most revealing moment came during testing. I could log in to the private instance and resolve a public hostname, yet an HTTP request to an external IPv4 address timed out. The NAT route already existed. The private subnet was using a different route table.

## Architecture and implementation

The lab used two Amazon Linux instances in a single Availability Zone. The public subnet held the jump host and the NAT gateway. The private subnet held the workload. Both instances had encrypted EBS root volumes.

[![The administrator uses the internet gateway and jump host to reach the private instance. Separately, the private workload reaches external sites through the public NAT gateway and internet gateway.](network-path.svg)](network-path.svg)

<details>
<summary>View the detailed Mermaid flow</summary>

```mermaid
flowchart LR
    Mac["Administrator's Mac"]
    Site["External HTTPS service"]
    subgraph VPC["VPC · 10.0.0.0/16"]
        IGW["Internet gateway"]
        subgraph AZ["One Availability Zone"]
            subgraph Public["Public subnet · 10.0.1.0/24"]
                Jump["EC2 jump host"]
                NAT["Public NAT gateway"]
            end
            subgraph Private["Private subnet · 10.0.2.0/24"]
                Workload["EC2 workload"]
            end
        end
    end
    Mac -->|SSH to jump host| IGW
    IGW -->|Inbound SSH| Jump
    Jump -->|Second SSH session via local route| Workload
    Workload -->|IPv4 default route| NAT
    NAT -->|Outbound via public subnet| IGW
    IGW -->|Source is the NAT Elastic IP| Site
```

</details>

## Security controls

| Connection | Routing decision | Access decision |
| --- | --- | --- |
| Mac → jump host | The client addressed the jump host's public IPv4 address through the VPC internet gateway. | The jump host security group allowed TCP 22 from the administrator's current public IPv4 address (`/32`). |
| Jump host → private instance | The jump host opened a second session to the instance's private IP. The VPC's `10.0.0.0/16 → local` route covered that destination. | The private instance's security group allowed TCP 22 from the jump host's security group. Another instance in that public subnet would need an allowed source to connect. |
| Private instance → external service | After the fix, the private subnet used `0.0.0.0/0 → public NAT gateway`. Internet-bound traffic continued through the internet gateway. | The workload initiated the connection. The external service saw the NAT gateway's Elastic IP. The NAT gateway accepted return traffic for that connection. |

I created the subnets and gateways, configured the route tables and security groups, then launched the instances. AWS managed the NAT infrastructure. I was responsible for associating the right table with each subnet, assigning security groups, and protecting the SSH credential. The public NAT gateway provided outbound connectivity. Destination restrictions would require a separate egress policy. [AWS route tables](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-route-tables.html) · [NAT gateway behavior](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-nat-gateway.html) · [Security group references](https://docs.aws.amazon.com/vpc/latest/userguide/security-group-rules.html#security-group-referencing)

## Validation and troubleshooting

I ran the network checks from the **private instance**. Running them from the jump host would have tested a different subnet and a different internet path.

| Step | What my lab record reports | What I could conclude |
| --- | --- | --- |
| 1. Check name resolution | `getent hosts aws.amazon.com` returned an address. | The resolver answered for that hostname. Internet connectivity still needed a separate test. |
| 2. Remove DNS from the request | `curl -I --connect-timeout 5 http://1.1.1.1` timed out. | A request to a literal IPv4 address also failed. This narrowed the investigation to connectivity, while leaving several possible causes. |
| 3. Trace the subnet's effective route | The intended private table had an active default route to the NAT gateway. The private subnet had no explicit association and used the VPC's main table. | The route I had inspected did not govern traffic from the instance. SSH had worked because its destination was inside the VPC. |
| 4. Change one association and retest | I associated the private subnet with the intended table. Both requests then succeeded. The HTTPS request to the AWS website returned HTTP/2 200. | The subnet association was the recorded fix. The private instance could complete an external web request. |
| 5. Identify the egress address | The response from Amazon's Check IP service matched the NAT gateway's Elastic IP. | This tied the successful connection to the intended egress address. A successful HTTP response alone would not identify it. |

**Evidence boundary.** These observations come from the *Secure VPC Study Script* (steps 19–27) and the *5-Minute Exam Wrap-Up* (sections 3–5). The available material is a written test record. One detail remains open: I created a custom public route table, but during teardown the public subnet had no explicit association with it. The earlier connectivity tests establish a working internet path. Identifying the exact public-side table in effect at test time would require a contemporaneous association record.

## Trade-offs, cost, and production recommendations

**Administrative access.** The jump host made each SSH hop easy to inspect. For the second hop, I temporarily copied the SSH private key onto that host. The private server already trusted connections from the jump host's security group. Someone able to read and use the copied key there could also authenticate to the private server. Restricting the network source and protecting the credential addressed different risks.

**Availability and cost.** One zone was sufficient to test routing and access controls. If a workload had to continue calling an external API through a zone outage, a second application copy would need a surviving outbound path. With zonal NAT gateways, that could mean routing each private subnet to a gateway in its own zone. A second gateway adds hourly cost even when idle. An application that can defer an overnight update has a different availability requirement. The lab recorded connectivity results only. A production sizing decision would also require peak connection counts and traffic volume. [AWS zonal NAT guidance](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html) · [NAT monitoring](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-nat-gateway-cloudwatch.html) · [VPC pricing](https://aws.amazon.com/vpc/pricing/)

## Teardown

I terminated the instances with their root volumes configured to delete on termination. I deleted the NAT gateway, then waited for its address association to clear before releasing the Elastic IP. That order mattered because an allocated public IPv4 address and a provisioned NAT gateway have separate charges. I then removed the custom route tables, internet gateway, custom security groups, subnets, and VPC. The notes record resource cleanup. They contain no billing reconciliation.

## What I would do differently

I would check the effective route table from each subnet as soon as I configured it. Before teardown, I would save a redacted record of each association and its routes alongside the before-and-after connectivity tests. That would have caught the private-side mistake earlier and answered the public-side question that my notes leave open.

I would also keep the SSH private key on my Mac and use SSH ProxyJump for the second hop. That preserves the two-hop path I wanted to learn while removing the need to store a reusable private key on the internet-facing host. For a repeat of this routing lab, I would keep the single-zone scope. I would add a second zone for a different experiment with a concrete acceptance test: the surviving workload must still reach its external dependency after losing the first zone. [OpenSSH ProxyJump](https://man.openbsd.org/ssh_config#ProxyJump)

## Artifact provenance

The Secure VPC study script and wrap-up record the routing incident. The public subnet’s exact route-table association at test time remains unverified. The SVG and Mermaid views reconstruct the documented design. Service artwork is embedded unchanged. [AWS Architecture Icons, CC BY-ND 2.0](https://github.com/awslabs/aws-icons-for-plantuml/blob/e26e2c05daf8b6bc4c764669fc2be04c314ccb8c/LICENSE)
