# Least-privilege S3 access from EC2

[Portfolio index](../../README.md)

## Business requirements

An application running on EC2 needs to find and download files from one private S3 bucket. How much access does that job require? In this design, the application can list the bucket and read its objects. An operator handles deletion during cleanup. That division keeps the application's permissions tied to its everyday work.

## Architecture and implementation

The administrator connects to the instance over SSH. The application uses its own IAM role to call S3. Those two connections serve different purposes, and each has its own access controls.

[![An administrator connects to EC2. An instance profile provides role credentials. Signed requests to the private S3 bucket are scoped to listing and reading.](role-access.svg)](role-access.svg)

<details>
<summary>View the detailed Mermaid flow</summary>

```mermaid
flowchart LR
    Role["IAM role trusted by EC2"] -->|Associated through instance profile| Instance["EC2 workload"]
    Instance -->|Signed list and read requests| Bucket["Private S3 bucket"]
    Operator["Administrator"] -->|SSH from approved source IP| Instance
```

</details>

## Security controls

The role's **trust policy** lets EC2 assume the role. An **instance profile** attaches the role to the instance, where the AWS CLI can use temporary credentials to sign requests. This avoids storing long-lived AWS access keys on the server. The role's **permissions policy** defines which S3 operations those requests can perform. [EC2 roles and instance profiles](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html)

The guide keeps S3 Block Public Access enabled and sets Object Ownership to *Bucket owner enforced*. Does that give the application read access? Block Public Access guards against public sharing. The application still needs permission through IAM. [S3 Block Public Access](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html)

### How the workload requirement shapes the policy

| What the application needs | Permission in the lab design |
| --- | --- |
| Find the available files | Grant `s3:ListBucket` on the bucket's Amazon Resource Name (ARN). Listing returns object keys, the names S3 uses to identify files in a bucket. |
| Read a file it found | Grant `s3:GetObject` on the objects in that bucket. The trailing `/*` in the resource ARN covers every key there. |
| Leave the source files intact | Omit `s3:DeleteObject`. If no other applicable policy grants deletion, S3 implicitly denies the request. |

What if the application already knew the one key it needed? I would drop the list permission and grant read access to that one object's ARN. The application could fetch its input directly. It would also need a policy change if the file name changed. The broader scope in this lab makes sense when the application must discover its inputs and may read any object in the bucket. [S3 operations and policy actions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-with-s3-policy-actions.html)

The standalone policy reconstructs the documented grants with a synthetic bucket name. [Inspect the policy JSON](artifacts/s3-read-policy.example.json)

<details>
<summary>View the permissions policy with an example bucket name</summary>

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

The first statement names the bucket. The second names its objects. These are the only actions this policy grants. AWS also evaluates other applicable policies when it handles a request, and an applicable explicit deny overrides an allow. [IAM policy evaluation](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic.html)

</details>

## Validation and troubleshooting

**What happened on the first run.** SSH timed out. The guide places the instance in a public subnet and restricts SSH to the administrator's IP, but the subnet's default route pointed to an unavailable internet gateway target. The route showed **Blackhole**. After the target was corrected, TCP port 22 became reachable. This is why I would check the route before troubleshooting an SSH key or changing the role's S3 permissions. [EC2 route states](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_Route.html)

**How to test S3 access.** Once connected to EC2, run the checks from the same CLI session. The guide gives the following *expected* outcomes. The actual identity and S3 responses from the run are still open for review.

| Check | Expected result | What you learn |
| --- | --- | --- |
| Run `aws sts get-caller-identity`. | The ARN identifies a session for the intended workload role. | Which identity the CLI is using. An attached role alone cannot tell you which credentials signed a request. |
| List the designated bucket. | The sample key appears. | The caller can discover files in this bucket. |
| Download that exact key. | The file opens locally with the expected contents. | The caller can also read the object itself. |
| Attempt to delete the disposable sample using the same role. | S3 returns `AccessDenied`. | Whether the role can delete a file it was able to read. |

The order matters. Checking the identity first helps catch a test run under the wrong credentials. Reading the sample before testing deletion establishes that the key exists and the caller can read it. A denial by itself tells you the request failed, but several policies could have caused it. [STS caller identity](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html)

If listing succeeds and a download fails, check the exact key, including capitalization, and the object ARN in the read grant. A metadata request (`HeadObject`) for a missing key in a general-purpose bucket can return 404 when the caller can list the bucket and 403 when it cannot. Keep the operation and caller identity alongside the error when diagnosing it. [S3 HeadObject error behavior](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html)

## Teardown

I completed the lab teardown. The guide's checklist covers the instance and its root volume, the bucket and its contents, and the dedicated IAM and network resources. Keeping cleanup with an authorized operator means the application can retain its read-only role through the end of the lab.

## Questions for review

The *Lab 2 Replication Guide* records the routing incident on page 4, describes the identity and S3 checks on pages 5–6, and lists the cleanup steps on page 7.

| Open question | Evidence that would answer it |
| --- | --- |
| Which role signed the S3 requests? | The caller identity from the test session, with account and instance identifiers redacted. |
| Did the listing and the download both succeed? | The result of each operation, using the same sample key. |
| What happened when the workload role attempted deletion? | The S3 response and whether the sample remained in the bucket. |
| What changed in the route table? | A redacted before-and-after record of the default route and its target. The guide records restored connectivity. |

## Trade-offs, cost, and production recommendations

A known object key would let me remove the list operation and its request cost. For a workload that discovers inputs, I would measure list frequency and the number of pages returned before changing the role or caching the inventory. The lab has no cost measurement.

I would save the subnet's effective route table while the fault was still visible, then capture it again after the fix. For the S3 checks, I would keep the redacted caller identity, listing, download, and deletion response together. That would let another engineer answer two questions from the evidence. How did the administrator regain access to the instance? Which S3 operations did the workload role permit?

## Artifact provenance

The replication guide documents the routing correction. Its identity and S3 command examples give expected results. The historical runtime responses remain outstanding. The SVG and Mermaid views reconstruct the documented design. Service artwork is embedded unchanged. [AWS Architecture Icons, CC BY-ND 2.0](https://github.com/awslabs/aws-icons-for-plantuml/blob/e26e2c05daf8b6bc4c764669fc2be04c314ccb8c/LICENSE)
