# Least-privilege S3 access from EC2

[Portfolio index](../../README.md)

A workload on EC2 needs to discover and download files from one private S3 bucket. Its job ends when it reads the data. The design gives the workload its own role with temporary credentials and limits discovery and read access to the designated bucket. Deleting objects during cleanup belongs to an operator with separate authority.

The guide records one first-run incident. SSH timed out, and the subnet's default route pointed to an unavailable internet gateway target. Its state was **Blackhole**. Correcting the target restored reachability on TCP port 22. The guide gives expected outputs for the subsequent identity and S3 checks. It does not include their observed results.

## Architecture

The replication guide specifies the following design. Its role and S3 tests are written as expected outcomes.

```mermaid
flowchart LR
    Role["IAM role trusted by EC2"] -->|Associated through instance profile| Instance["EC2 workload"]
    Instance -->|Signed list and read requests| Bucket["Private S3 bucket"]
    Operator["Administrator"] -->|SSH from approved source IP| Instance
```

The trust policy allows the EC2 service to assume the role. The instance profile makes that role available to the workload. The AWS CLI can then use temporary credentials to sign S3 requests. The permissions policy specifies which actions the role can take and on which resources. The guide calls for S3 Block Public Access and bucket-owner-enforced object ownership. Access is granted to the workload through IAM. [AWS guidance on EC2 roles and instance profiles](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html)

### How the workload requirement shapes the policy

| Requirement | Permission decision | How to verify the decision as the workload |
| --- | --- | --- |
| Discover available files | Grant `s3:ListBucket` on the bucket ARN. | List the bucket and check that the sample key appears. |
| Read whichever file is selected | Grant `s3:GetObject` on object ARNs in that bucket. The trailing `/*` covers every key there. | Download the listed key and check its contents. |
| Preserve source files after processing | Omit `s3:DeleteObject` from the workload policy. With no other applicable grant, deletion is implicitly denied. | Use the same role to attempt deletion of the disposable sample. Expect a denial. |

**When I would narrow the policy.** If the application received one fixed object key as input, it could fetch that object directly. I would remove bucket listing and scope the read grant to the exact object ARN. This would prevent the workload from discovering unrelated key names or reading a second object through this policy. A change to the input key would also require a policy update. The guide's broader read scope makes sense when discovery is part of the job and every object in the bucket is intended for that workload. [S3 operations and policy actions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-with-s3-policy-actions.html) · [IAM policy evaluation](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic.html)

<details>
<summary>See the guide's two permissions with a synthetic bucket name</summary>

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "s3:ListBucket",
      "Resource": "arn:aws:s3:::example-lab-bucket"
    },
    {
      "Effect": "Allow",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::example-lab-bucket/*"
    }
  ]
}
```

These are the permissions assigned to the role in the guide's design. Its separate trust policy names EC2 as the service allowed to assume the role. The wildcard covers object keys in this one bucket. The policy grants no write or delete action. In a real account, effective access also depends on other applicable policies. An applicable explicit deny overrides an allow. [IAM policy evaluation](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic.html)

</details>

## Diagnosis and validation

The first-run network incident and the authorization checks answer different questions. A TCP connection to the SSH port establishes reachability. A signed S3 request tests permissions for a specific principal, action, and resource.

| Check | What to look for | Evidence in the guide |
| --- | --- | --- |
| Inspect the default route after SSH times out | An available gateway target and a reachable SSH port | First-run account reports a blackhole route and restored port reachability after correction |
| Run `aws sts get-caller-identity` on EC2 | An assumed-role identity for the intended workload role | Expected identity pattern |
| List the designated bucket | The sample object key appears | Expected listing |
| Download the sample object | The file contents can be read locally | Expected successful download |
| Attempt deletion of the disposable sample under the same role | S3 returns `AccessDenied` | Expected denial |

A useful denial test starts with the caller identity, a known object, and a successful read. That gives the denied operation context. An access-denied response alone cannot identify which policy determined the outcome. The guide supplies the test procedure. The identity and three S3 outcomes still need confirmation from the run.

### How to interpret an unexpected result

- **SSH times out before authentication.** The first-run route existed but its target was unavailable. Inspect the effective route and its state before investigating the SSH key. A reachable port establishes that the transport path worked for that test. [EC2 route states](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_Route.html)
- **The CLI reports a different identity.** Check the caller from the same instance and session used for the S3 tests. The ARN returned by STS identifies the principal signing requests. Merely attaching a role to an instance does not establish which credentials a particular CLI invocation used. [STS caller identity](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html)
- **Listing works but reading fails.** Check the object permission, the object ARN, and the exact capitalization of the key. For a missing key in a general-purpose bucket, an S3 metadata request can return 404 when the caller can list the bucket and 403 when it cannot. Record the operation and caller alongside the error. [S3 HeadObject error behavior](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html)

## Trade-offs and teardown

Using an instance role avoids distributing long-lived access keys to the workload. The guide uses a public subnet and source-restricted SSH for administration. In reviewing this design, I would treat that administrative path and the workload's S3 access as separate decisions. Changing an S3 permission would not repair the broken SSH route.

I completed the lab teardown. The guide's cleanup sequence covers EC2 and its root volume, the bucket and its contents, and dedicated IAM and network resources. Assigning cleanup to an authorized operator preserves the workload's read-only scope throughout its lifetime.

## Questions for review

The *Lab 2 Replication Guide* describes the first-run route incident on page 4, the identity and S3 tests on pages 5–6, and the teardown checklist on page 7. These questions preserve what a reviewer would need to distinguish a written design from a verified run.

| Question | What would settle it |
| --- | --- |
| Which role signed the S3 requests? | A redacted caller-identity result from the test session. Keep the assumed-role pattern and omit account and instance identifiers. |
| Did listing the designated bucket and downloading the exact sample key both succeed? | The observed result of each operation. A successful listing alone establishes no permission to read an object. |
| What happened when that same role attempted to delete the disposable sample? | The actual response and whether the object remained. A test expectation is recorded above. |
| Which resource did the original blackhole route target, and what changed? | The guide confirms the unavailable target and recovery. A sanitized before-and-after route record would establish the precise configuration change. |

**Design discussion.** Would the permission set change if the workload received one known key? Would S3 Block Public Access alone authorize the read? The first question changes the workload requirement. The second tests the distinction between guarding against public access and granting a particular role permission to read. [S3 Block Public Access](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html)

## What I would do differently

On a repeat run, I would capture the effective route and target state before changing them. Once connected, I would save a redacted record of the caller identity, listing, download, and attempted deletion from the same session. Together those observations would let a reviewer trace the result from the network path to the principal and then to the exact permission boundary.
