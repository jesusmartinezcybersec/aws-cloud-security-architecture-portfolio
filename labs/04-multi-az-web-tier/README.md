# A multi-AZ web tier behind an Application Load Balancer

[Portfolio index](../../README.md)

## Business requirements

When I terminated one of two private web servers, EC2 Auto Scaling launched a replacement and the load balancer returned to two healthy targets. A browser request also received HTTP 503 during recovery. The fleet recovered automatically, but a user still experienced an interruption. That was the most important result of this lab.

The requirement was to serve a stateless web page through one public endpoint, keep the EC2 instances private, and replace a failed server without an operator launching one. I also configured CPU-based scaling and tested how the fleet responded to a short burst of HTTP requests.

## Architecture and implementation

The browser connected to an internet-facing Application Load Balancer (ALB) spanning two public subnets. Its HTTP listener forwarded requests to a target group with one EC2 instance in each of two Availability Zones. The public subnets had a default route to an internet gateway. The private subnets needed only the VPC-local route for traffic between the ALB and the targets.

[![An internet-facing ALB forwards HTTP to private instances in two zones. Only the ALB security group is admitted on port 80. The Auto Scaling group maintains the fleet.](web-tier.svg)](web-tier.svg)

<details>
<summary>View the detailed Mermaid flow</summary>

```mermaid
flowchart TD
    Client["Browser"] -->|HTTP on port 80| ALB["Public ALB in zones A and B"]
    ALB -->|HTTP listener| TG["Web target group"]
    TG --> A["Private EC2 in zone A"]
    TG --> B["Private EC2 in zone B"]
    ASG["EC2 Auto Scaling group"] -.->|Launch and register| A
    ASG -.->|Launch and register| B
```

</details>

## Security controls

**Where to allow traffic.** The ALB security group accepted public HTTP on port 80. The web servers accepted port 80 only from the ALB security group. That rule covered both user requests forwarded by the ALB and its health probes. The instances had private addresses and no SSH key pair. The lab used plaintext HTTP, including on the public listener. [AWS guidance on ALB security groups](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-update-security-groups.html)

**How to start without internet egress.** The launch template used Amazon Linux 2023 on `t3.micro` instances. User data wrote the web page and a static `/health` file, then started the image's Python HTTP server under `systemd`. Each replacement could recreate the page from local tools. This made a NAT gateway unnecessary for bootstrap and avoided its hourly charge. Introducing a package download into that script would create a new network dependency. [AWS NAT gateway pricing](https://aws.amazon.com/vpc/pricing/)

## What “healthy” meant in this build

These selected settings are reconstructed from the runbook in review-friendly JSON. [Compare health checks and scaling settings](artifacts/health-and-scaling.example.json)

| Decision | Configuration | What it answered |
| --- | --- | --- |
| Send a request to a target | HTTP `/health` on port 80, success code 200, 30-second interval, 5-second timeout | Could the ALB reach the web process and read the file? A running instance alone could not answer that question. |
| Replace an unhealthy instance | Auto Scaling used ELB health checks with a 300-second grace period | After startup grace, Auto Scaling could act on unhealthy-target reports. The ALB continued probing during that grace period. |
| Grow or shrink the fleet | Minimum 2, desired 2, maximum 4. Average CPU target 50%, instance warmup 300 seconds | The group maintained two instances at baseline. Warmup governed how newly launched instances contributed to scaling metrics. The limit of four set a ceiling on growth. |

The two 300-second settings served different purposes. Neither provided a recovery-time guarantee. Also, the health file was static. A 200 established that this simple web server could respond. A production application with downstream dependencies would need a readiness check suited to its failure modes. [ALB target health](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html) · [Health-check grace period](https://docs.aws.amazon.com/autoscaling/ec2/userguide/health-check-grace-period.html) · [Target tracking and instance warmup](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-scaling-target-tracking.html)

## Validation and troubleshooting

### Where the build failed

| Signal | What the lab record supports | Decision |
| --- | --- | --- |
| A registered target showed *Unused*. | A subnet named “Private B” was in a third zone outside the ALB's two enabled zones. | I selected a corrected private subnet in the intended zone, associated its private route table, and updated the group's subnet selection. |
| A health check timed out. | One instance had the default security group. It lacked the intended rule allowing HTTP from the ALB. | Launch template version 2 corrected the group. Replacing the instance applied the revised launch settings. |
| A subsequent target failed its application health check. | The system log showed a cloud-init user-data failure. It identified the startup stage but omitted the failing command. | Version 3 added console logging and service checks. Fresh instances launched from that version became healthy. |
| Auto Scaling activity reported a failed launch. | The account hit its 16-vCPU On-Demand quota. The activity record does not establish which other instances consumed the remaining capacity. | Before a live rollout, I would check available vCPU quota alongside desired and maximum instance counts. |

During troubleshooting, I canceled an instance refresh and reset the lab group to zero before bringing it back to two with the updated template. That reset intentionally removed serving capacity. It was a separate event from the single-instance recovery test below. A rolling refresh for a live workload would need enough healthy capacity and quota for replacements. [AWS instance refresh](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-instance-refresh.html)

### What the tests established

| Test | What I observed | What I could conclude |
| --- | --- | --- |
| Refresh the page through the ALB's DNS name | The backend hostname printed in the page changed between requests. Both targets were healthy in different zones. | Multiple private servers handled requests through the public endpoint. The hostname came from the page content. |
| Terminate one group-owned instance | Auto Scaling launched a replacement. The target group returned to two healthy servers. A transient 503 occurred. | The group restored its desired count. The record gives neither the duration nor the cause of the interruption. This exercised a single instance failure. |
| Send HTTP requests from AWS CloudShell using 10 workers for 120 seconds | 5,824 successes and zero failures during this run. Peak observed group-average CPU was about 1.33%, well below the 50% target. The group did not scale out. | The fleet served this static workload at baseline capacity. The run did not exercise CPU-triggered growth or establish maximum throughput. |

These observations come from sections 8–10 of the *Lab 4 Runbook*. Its CloudWatch instructions use the group-average CPU statistic over a one-hour viewing window. The written record gives the observed peak. Time-aligned CPU samples, request latencies, and a continuous client trace during replacement would be needed for a closer analysis.

## Trade-offs, cost, and production recommendations

- **Protect the public connection.** Use an HTTPS listener with a certificate and replace the internal hostname in the public page with a non-identifying diagnostic label. The hostname served a purpose in the lab because it made backend selection visible. [ALB listeners](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-listeners.html)
- **Choose a scaling signal against a service requirement.** I would first define an acceptable response time and measure it as request volume increases. If requests have a reasonably consistent cost and CPU stays low, I would evaluate `ALBRequestCountPerTarget`. Adding an instance can reduce the requests handled by each target even while total incoming traffic stays constant. [AWS target tracking metrics](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-scaling-target-tracking.html)
- **Price the capacity needed during failure.** Two running servers were the lab's baseline cost. To survive a zone loss at peak traffic, the surviving zone needs enough capacity to serve users while replacements start. I would test that requirement before paying for more standing capacity or relying on scale-out. An active ALB also incurs load balancer hours and capacity-unit charges. The lab record provides no measured cost total. [Elastic Load Balancing pricing](https://aws.amazon.com/elasticloadbalancing/pricing/)

## Teardown

I completed teardown. The important dependency was the Auto Scaling group. Terminating a managed instance while desired capacity was still two had already demonstrated that the group would launch another. The runbook therefore retires the group or brings its minimum and desired counts to zero before clearing the fleet. Cleanup then covers the ALB, target group, launch template, remaining storage, security groups, and VPC resources.

## Questions for review

| What remains open? | Evidence that would answer it |
| --- | --- |
| Where did the 503 originate, and how long were requests affected? | Timestamped client probes, ALB access-log entries showing load balancer and target status codes, target-health changes, and the replacement timeline. |
| Which command failed in version 2? | Redacted cloud-init output from the affected launch. Success on version 3 alone cannot identify the earlier failure. |
| Why did an earlier registration attempt report the wrong VPC? | The affected instance's subnet and VPC, the target group's VPC, and the event timestamp. The later corrected configuration is documented. |
| What consumed vCPU quota when a replacement launch failed? | Concurrent On-Demand usage and Auto Scaling activity from the same interval. Overlapping replacements are one possibility. |

<details>
<summary>Architecture study and walkthrough notes</summary>

| SAA-C03 domain | Question to discuss using this build |
| --- | --- |
| Design Secure Architectures · 30% | Trace one browser request. Where does public access end, and which rule admits the forwarded request to EC2? |
| Design Resilient Architectures · 26% | How can a group recover its desired count while a user sees a 503? What additional test would cover loss of a zone? |
| Design High-Performing Architectures · 24% | What observation would support using requests per target as a scaling signal for this workload? |
| Design Cost-Optimized Architectures · 20% | Which startup choice avoided a NAT gateway, and what availability requirement would justify paying for spare compute? |

For a walkthrough, start with the diagram, follow the instance termination from the browser to the group activity record, then compare that event with the separate load test. The 503 belongs to the recovery test. The zero failed requests belong to the load test. [AWS exam domain definitions](https://docs.aws.amazon.com/aws-certification/latest/solutions-architect-associate-03.html)

</details>

## What I would do differently

On a repeat run, I would start a timestamped client probe before terminating the instance and keep it running until the replacement passed health checks. I would save the matching ALB access logs and Auto Scaling events. Reaching two healthy targets told me the fleet recovered. Those three records together would let me explain what a user experienced while it recovered. [ALB access log fields](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-access-logs.html)

## Artifact provenance

The runbook supplies the reported launch failures, load-test counts, and replacement outcome. The interruption duration and failed bootstrap command remain unresolved. The SVG and Mermaid views reconstruct the documented design. Service artwork is embedded unchanged. [AWS Architecture Icons, CC BY-ND 2.0](https://github.com/awslabs/aws-icons-for-plantuml/blob/e26e2c05daf8b6bc4c764669fc2be04c314ccb8c/LICENSE)
