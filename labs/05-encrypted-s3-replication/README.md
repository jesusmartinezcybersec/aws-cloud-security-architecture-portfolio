# Protecting and replicating private documents in Amazon S3

[Portfolio index](../../README.md)

## Business requirements

I needed a private document written in Northern Virginia to reach Oregon encrypted under a key managed in Oregon. I followed one new document across both Regions to check that requirement. The source version reached `COMPLETED`, the replica appeared in Oregon, and its encryption properties showed the Oregon key. The next acceptance test would be to open that copy as the person or application responsible for recovery.

## Architecture and implementation

[![A new document version in Northern Virginia is encrypted with the source key. S3 assumes the replication role and asynchronously writes the replica to a private Oregon bucket using the destination key.](replication-path.svg)](replication-path.svg)

[Open the full-size diagram](replication-path.svg)

<details>
<summary>View the replication path in Mermaid</summary>

```mermaid
flowchart TD
    Source["Northern Virginia · us-east-1<br/>New version under the source key"]
    Copy["S3 assumes the replication role<br/>Eligible versions copy asynchronously"]
    Replica["Oregon · us-west-2<br/>Replica under the destination key"]
    Source --> Copy --> Replica
```

</details>

1. **Prepare the buckets.** I enabled versioning on both buckets, blocked public access, and disabled ACLs. Each bucket used server-side encryption with AWS Key Management Service (SSE-KMS), a customer-managed key in its own Region, and an S3 Bucket Key.
2. **Authorize the copy.** I gave Amazon S3 a replication role and set the source rule to cover all objects. Encrypted replication required an explicit opt-in for SSE-KMS objects and a destination key in Oregon. The two bucket defaults alone would have left that step incomplete. [AWS encrypted replication](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-config-for-kms-objects.html)
3. **Write after the rule is active.** I uploaded a new object so its eligibility was clear. Existing versions were outside this live test, and I did not run a backfill. That distinction matters for a document repository that already has years of records.

## Security controls

| Actor or control | Scope in this build | Why it matters |
| --- | --- | --- |
| Document role | Trusted EC2. Its policy granted `s3:ListBucket` on the source bucket and `s3:GetObject` and `s3:PutObject` on its objects. The source key policy included limited use permissions for the role. | A workload can list document names and work with document contents. Reading encrypted contents also requires authorization to decrypt with the source key. No EC2 instance exercised the role during this lab. |
| S3 replication role | Trusted Amazon S3. It could inspect the source configuration, read versions and their metadata, write replicas, and use the regional keys for the copy. | The service can copy a version without giving the document role access to the recovery bucket. A successful copy exercises the service role. A recovery reader uses its own permissions. |
| Source bucket policy | Explicitly denied S3 requests to the bucket or its objects when `aws:SecureTransport` was false. | A role's allow cannot override that deny. The report records the policy configuration. A rejected HTTP request would supply runtime evidence for this control. |

One detail worth reviewing is `s3:ReplicateDelete`. The replication role had that permission, while the rule had **delete-marker replication disabled**. The permission sets a limit on what S3 may do. The rule determines which eligible changes it actually copies. For a production rule intended to keep source delete markers local, I would review whether the role still needs the delete permission. [AWS delete marker replication](https://docs.aws.amazon.com/AmazonS3/latest/userguide/delete-marker-replication.html)

## Validation and troubleshooting

The *Lab 5 Implementation & Validation Report* reconstructs the session from recorded checkpoints. The observations below come from that report. The accompanying study guide provides design context. Original console captures, API output, and request timestamps were unavailable for this write-up.

| Check in the session | Recorded result | What the result establishes |
| --- | --- | --- |
| Upload a new test document in Northern Virginia after activating the rule. | The new source object was created. | The test used a write eligible for live replication. |
| Inspect replication status on that object. | The source showed `COMPLETED`. | S3 reported finishing replication for the tested object. |
| Locate the document in the Oregon bucket and inspect **the object's** encryption properties. | The replica was present with SSE-KMS, the Oregon key, and S3 Bucket Key enabled. | The individual copy used the intended key. Looking only at the destination bucket's default would have left that question open. |

The report records a successful copy. If a future test stalls, my first check would be the upload time relative to rule activation and the source object's status. For a failed eligible version, I would check the encrypted-object opt-in, destination key selection, and the replication role's access in both Regions. If the copy exists but a recovery read fails, I would investigate the reader's object access and destination-key decrypt permission. Those are different authorization paths. [AWS replication status](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-status.html) · [AWS encrypted replication permissions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-config-for-kms-objects.html)

## Recovering an earlier document

**Accidental overwrite or delete.** Overwriting a document under the same object key produced two versions. An ordinary delete then created a delete marker, hiding the document from a normal read while earlier versions remained. Removing the current marker can make the previous version visible again. That last step was discussed, and the record ends before a successful read of the restored version. An unwanted overwrite can also replicate, so an available regional copy and a known-good historical version answer different recovery questions. [Restoring S3 object versions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/RestoringPreviousVersions.html)

**Retention against deletion.** A separate Object Lock exercise recorded governance retention on an object version. In governance mode, bypass requires specific authority and an explicit bypass request. A legal hold independently protects a version until an authorized user removes the hold. The notes identify different buckets for this exercise and do not confirm an active legal hold. There is consequently no basis to claim that the replicated test document had either protection. [AWS Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html)

The lifecycle example reconstructs the all-object scope and noncurrent transition. Its rule ID is synthetic. [Inspect the lifecycle configuration](artifacts/noncurrent-lifecycle.example.json)

**Archiving older versions.** An enabled source lifecycle rule targeted noncurrent versions for S3 Glacier Flexible Retrieval after 30 days, with no permanent expiration. The clock starts when a version becomes noncurrent. Under S3's current default transition behavior, objects smaller than 128 KB generally stay in their existing class unless the configuration overrides that default. This matters for the small lab documents. The recorded result was a configured rule. An actual transition and retrieval remain unmeasured. [S3 lifecycle transition considerations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html)

## Trade-offs, cost, and production recommendations

| Requirement | Decision I would take to a design review |
| --- | --- |
| Recover after losing access to one Region | Versioning in one Region helps with an overwrite. A second Region adds a separate copy, regional key, and access path to maintain. I would test retrieval using the intended recovery identity and a known-good version. |
| Know how far behind the copy can fall | Replication is asynchronous. Replication metrics and S3 Replication Time Control were disabled in this lab. For a workload with a recovery point objective, I would agree on the tolerable data-loss window, monitor replication delay, and assess whether a time commitment is warranted. One completed object gives no lag distribution. [S3 Replication Time Control](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-time-control.html) |
| Keep older versions affordable and usable | A second copy adds storage, replication requests, and inter-Region transfer costs. Bucket Keys can reduce KMS request traffic. Before moving older versions to archive, I would compare eligible object sizes, restore frequency, retrieval delay, and how long versions must be kept. With no expiration, version storage can keep growing. [S3 pricing](https://aws.amazon.com/s3/pricing/) · [S3 Bucket Keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucket-key.html) |

## Teardown and reflection

I completed teardown after the report's last checkpoint. The cleanup plan accounted for versions and delete markers in both Regions, retention or holds on protected versions, and dependencies on the IAM roles and keys. The ordering mattered most for KMS. Any retained document that still needs to be read also needs its decryption key. The report preserves the cleanup plan. My later confirmation records completion of the lab as a whole.

If I ran this again, I would keep the same three checks and add a fourth. I would upload a synthetic document with a known checksum, record the time, then use the intended recovery identity in Oregon to download the replica and compare its contents. I would record when the replica first appeared and when the verified read succeeded. That would let me explain how long this copy took, who could recover it, and whether they got back the document I wrote. A workload recovery-time target would still require a timed application recovery exercise.

<details>
<summary>Questions for technical review</summary>

- **Security.** What redacted evidence would demonstrate an authorized encrypted read by the document role and a rejected request over insecure transport?
- **Resilience.** Was the previous version readable after the delete marker was removed? Which bucket and version had governance retention, and was a legal hold active?
- **Performance.** How much replication delay and archive retrieval delay can the workload tolerate? What would a representative test measure?
- **Cost.** What share of noncurrent versions qualifies for transition, and when does keeping a second copy or an archived version stop serving a business requirement?

</details>

## Artifact provenance

The reconstructed session report is the source for the replication observation. The lifecycle JSON is an example of the documented configuration. The SVG and Mermaid views reconstruct the documented design. Service artwork is embedded unchanged. [AWS Architecture Icons, CC BY-ND 2.0](https://github.com/awslabs/aws-icons-for-plantuml/blob/e26e2c05daf8b6bc4c764669fc2be04c314ccb8c/LICENSE)
