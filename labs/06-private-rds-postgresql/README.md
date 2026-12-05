# Keeping a private PostgreSQL order database available and recoverable

[Portfolio index](../../README.md)

## Business requirements

An order system needs to keep taking writes when an Availability Zone fails, recover an order after an accidental change, and serve reports without sending every query to the writer. I tested those requirements separately on Amazon RDS for PostgreSQL. A controlled failover moved the writer to the other zone. Two restores returned different, expected sets of orders. A separate read replica rejected an insert and later returned the same order I had committed on the writer.

## Architecture and implementation

[Open the full-size access and replication diagram](database-path.svg)

![Session Manager provides access to an EC2 client. The client connects privately to the PostgreSQL writer. The writer has a synchronous standby for failover and a separate asynchronous replica for reads.](database-path.svg)

<details>
<summary>View the logical topology in Mermaid</summary>

```mermaid
flowchart TD
    S["Session Manager"] --- C["EC2 database client"]
    C -->|TLS on port 5432| W["Private PostgreSQL writer"]
    W -->|Synchronous| H["Multi-AZ standby"]
    W -->|Asynchronous| R["Read replica"]
    C -. Reporting query .-> R
```

</details>

I ran the SQL client on an Amazon Linux EC2 instance in a public subnet. Session Manager provided the administrative session. The client security group had no inbound rules, and the instance profile allowed the SSM Agent to communicate with Systems Manager. From that shell, PostgreSQL traffic used the local VPC route. The database security group accepted TCP 5432 only from the client security group. Neither the internet gateway nor a NAT gateway was needed for that database connection.

## Security controls

RDS used private subnets across two Availability Zones in Northern Virginia. The writer used 20 GiB of gp3 storage encrypted with the AWS managed RDS key. For encryption in transit, I configured the PostgreSQL client with the regional RDS CA bundle and `verify-full`, which checks the server certificate and hostname. The observed session negotiated TLS 1.3. Establishing whether every client must use TLS would require checking the database's enforcement settings. [AWS guidance on TLS for PostgreSQL](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html)

## Validation and troubleshooting

### Four drills, four acceptance criteria

| Requirement | What I did | What I observed |
| --- | --- | --- |
| Keep a writer available after an AZ failure | Triggered a controlled failover on a traditional Multi-AZ DB instance. | The writer changed from `us-east-1a` to `us-east-1b`. The writer endpoint name stayed the same. Client reconnection time was unmeasured. |
| Recover the baseline order book | Took a manual snapshot and restored it to a separate instance. | A query on the restored database returned the three original orders. The live writer remained a separate instance. |
| Recover an order from a specific time | Selected a point within the seven-day automated backup window and restored to another instance. | The restored database returned the three original orders **plus a fourth test order for 500.00**. That fourth row distinguished the chosen recovery point from the snapshot baseline. |
| Serve reporting reads | Connected separately to a Single-AZ read replica and the writer. Attempted a replica write, then committed a new test order on the writer and queried the replica. | The replica rejected the write. Order **5** for **750.00** subsequently appeared on the replica. The test demonstrated propagation of one commit. |

The failover and restore outcomes come from the implementation report. Its terminal captures show the replica's read-only state, the successful writer insert, and the replica query. The linked capture is the original query result supplied in the report. [Inspect the replica readback](replica-readback.png)

### When the writer changes zones

The Multi-AZ deployment kept a synchronous standby in a second zone. That standby took over the writer role during the drill. Applications continue to use the writer endpoint, but an existing connection can break during failover. A useful application test would time the interval between the last successful write and the first successful write after reconnection. Writer placement alone cannot establish the interruption a customer experiences. [AWS Multi-AZ failover behavior](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.Failover.html)

### When the wrong change has already committed

A standby can faithfully carry an accidental change into the other zone. In that situation I would choose a recovery point, restore to a new instance, and inspect the affected records before deciding how to reconcile them with subsequent valid orders. A manual snapshot gave me a known baseline. Point-in-time recovery let me select a different historical state within the retention window. The lab verified each restored state by querying it. A production exercise would also have to account for recovery time and valid orders accepted since the chosen point. [Restoring a DB snapshot](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_RestoreFromSnapshot.html) · [Point-in-time recovery](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_PIT.html)

### When a report can tolerate stale data

The separate replica had its own endpoint. On that connection, `pg_is_in_recovery()` returned true, `transaction_read_only` was on, and PostgreSQL rejected an insert. The later readback of order 5 answered a different question: could a transaction committed on the writer become visible to a reporting client? For an order confirmation that must immediately show a customer's purchase, I would read from the writer. A report with an agreed freshness tolerance can use the replica. [RDS read replicas](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ReadRepl.html)

The short CloudWatch capture peaked at approximately 33 seconds of `ReplicaLag` and ended near 25 seconds. Neither value measures how long order 5 took to arrive. PostgreSQL can report lag on an idle source because the metric reflects time since the last replayed transaction. I would pair the metric with source write activity and timed readbacks before changing instance size or promising report freshness. [AWS guidance on interpreting RDS replica lag](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Best_Practice_Recommended_Alarms_AWS_Services.html)

**Troubleshooting access.** During setup I reset the database credential, connected successfully, and created the application database. The client also warned that its major version was older than the server's. The captured SQL succeeded despite the warning. In a repeat build I would match the client major version and check network reachability, certificate verification, and database login as distinct steps.

## Trade-offs, cost, and production recommendations

- **A private administration option.** The separate practice scenario removes internet egress from the EC2 client. In that design I would use a private subnet and Systems Manager interface endpoints, enable private DNS, and allow HTTPS from the client to the endpoint security group. The agent needs instance permissions, and the operator needs authorization to start the session. The implemented client used a public subnet. [AWS Systems Manager VPC endpoint guidance](https://docs.aws.amazon.com/systems-manager/latest/userguide/setup-create-vpc.html)
- **Cost and scope.** The standby supported writer availability. The separate reader added reporting capacity and another running instance. The restores also created billable instances. Before retaining the reader for production I would measure reporting demand, writer load, and acceptable staleness. All drills took place in one Region. A regional recovery commitment would need its own design and test.
- **Teardown.** I completed the lab teardown after the implementation report's last checkpoint. Its cleanup plan covered the replica and restore instances, primary and backup retention choices, EC2 client, and dependent network and IAM resources. The report recorded no final billing measurement.

## What I would measure next time

I would keep the fourth historical order and the separate replica test order. They made each drill answerable with a query. On a repeat run, I would also timestamp three events from the client's perspective: the first successful write after failover, the first verified read on a restored instance, and the first replica read that sees a newly committed order. Each interval supports a different business decision about checkout downtime, recovery time, or report freshness.

<details>
<summary>Questions for technical review</summary>

- **Security.** Which evidence shows that this SQL session verified the server, and what additional check would show that plaintext connections are rejected?
- **Resilience.** If an order is deleted at 2 p.m. and valid sales continue, which recovery point would you choose, and how would you preserve later sales?
- **Performance.** Which reads must go to the writer, and how stale can a reporting read be before it misleads someone?
- **Cost.** What measurements would justify keeping a separate reader running between reporting periods?

</details>

## Artifact provenance

The report records the drills. The linked terminal capture is supplied evidence for the replica readback. Application recovery time was unmeasured. The SVG and Mermaid views reconstruct the documented design. Service artwork is embedded unchanged. [AWS Architecture Icons, CC BY-ND 2.0](https://github.com/awslabs/aws-icons-for-plantuml/blob/e26e2c05daf8b6bc4c764669fc2be04c314ccb8c/LICENSE)
