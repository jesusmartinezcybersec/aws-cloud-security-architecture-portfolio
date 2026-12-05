# Keeping inventory moving when payment processing stops

[Portfolio index](../../README.md)

## Business requirements

Checkout produces one order, but payment and inventory each need their own copy. I gave each worker a queue so I could pause one side of checkout and recover its work independently. Five orders waited for payment while inventory kept processing. I then tested a harder case: what should an operator do when the worker is running but the same payment keeps failing?

## Architecture and implementation

[![A Standard SNS topic delivers a copy of each order to independent payment and inventory SQS queues. Each queue feeds its own Lambda worker and has its own dead-letter queue.](order-flow.svg)](order-flow.svg)

[Open the full-size architecture diagram](order-flow.svg)

<details>
<summary>View the event flow in Mermaid</summary>

```mermaid
flowchart TD
    P["CloudShell publishes a synthetic order"] --> T["SNS Standard topic"]
    T --> QP["Payment queue"]
    T --> QI["Inventory queue"]
    QP --> LP["Payment Lambda"]
    QI --> LI["Inventory Lambda"]
    QP -. Repeated failures .-> DP["Payment DLQ"]
    QI -. Repeated failures .-> DI["Inventory DLQ"]
```

</details>

I published a synthetic `OrderCreated` event from CloudShell in Northern Virginia. Amazon SNS delivered a copy to each subscribed Standard SQS queue. Each Lambda event source mapping polled its own queue, invoked its worker, and deleted the message after successful processing. This gave me a separate backlog, retry policy, and recovery path for each business operation. Two workers polling one shared queue would compete for orders, even though both need to see each order. [Lambda polling and message processing](https://docs.aws.amazon.com/lambda/latest/dg/with-sqs.html)

## Security controls

Each source queue's policy allowed the SNS service to send messages only from the designated order topic. That source restriction matters for a payment worker: trusting SNS without identifying the authorized topic would broaden who could feed it work through the service. Each Lambda had a separate execution role with logging permissions and SQS access scoped to its own source queue. The inventory worker had no reason to receive or delete pending payments. All four queues used SQS-managed encryption at rest. [SNS queue policy guidance](https://docs.aws.amazon.com/sns/latest/dg/subscribe-sqs-queue-to-sns-topic.html)

This reconstructed queue policy wraps the documented statement in a policy document. Replace its two placeholders before any separate deployment review. [Inspect the policy JSON](artifacts/sns-to-sqs.example.json)

<details>
<summary>Inspect the SNS delivery permission</summary>

This excerpt from the report's policy template uses placeholders for the two resource identifiers. The queue being protected belongs in `Resource`. The topic allowed to send to it belongs in `aws:SourceArn`.

```json
{
  "Effect": "Allow",
  "Principal": { "Service": "sns.amazonaws.com" },
  "Action": "sqs:SendMessage",
  "Resource": "<PAYMENT_QUEUE_ARN>",
  "Condition": {
    "ArnEquals": { "aws:SourceArn": "<ORDERS_TOPIC_ARN>" }
  }
}
```

</details>

## Validation and troubleshooting

### Two ways for payment to fall behind

| | Consumer paused | Consumer running, handler failing |
| --- | --- | --- |
| What I changed | Disabled the payment queue's Lambda event source mapping. | Kept the mapping enabled and made the handler raise an exception for order 017. |
| What I sent | Five orders with distinct IDs, 012 through 016. | Five separate publications with the **same business order ID**, 017. |
| Where the work went | Five messages waited in the payment source queue. Inventory kept processing. | The payment worker logged repeated exceptions. Five messages accumulated in the payment dead-letter queue (DLQ). Inventory remained healthy. |
| How I recovered it | Re-enabled the mapping. The worker processed the five waiting orders. | Removed the exception, deployed the corrected handler, then redrove the messages from the DLQ to the payment source queue. Five success entries followed. |

The recovery decision depended on whether anything was *receiving* the messages. While the mapping was disabled, work stayed available in the source queue. In the exception drill, a receive hid the message for the 60-second visibility timeout. A failed invocation left it eligible to be received again. Each function had a 10-second timeout and received one message per batch. Both queues used a maximum receive count of three and a dedicated DLQ restricted to its paired source. Retention was four days on the source and seven on the DLQ. For Standard queues, expiry still counts from the original enqueue time. [Lambda timeout guidance](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html) · [SQS dead-letter queue behavior](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html)

### What the on-call engineer could see

In a separate alarm drill I paused payment again and published orders 018 through 022. The SQS capture below shows **five available and zero in flight** on payment. Inventory and both DLQs show zero available. The disabled mapping and the queue counts together explain where work was waiting. An empty inventory queue alone would be ambiguous. The baseline worker logs and the earlier pause drill supply the evidence that inventory consumed orders.

[![SQS console showing five available payment messages, zero payment messages in flight, and zero available messages in the other three queues.](payment-backlog.png)](payment-backlog.png)

CloudWatch entered ALARM at **07:22 UTC**. The threshold was a one-minute maximum of at least three visible payment messages for one evaluation period. The alarm capture also shows **no actions**. An operator could see the state change in the console, but no notification was configured. After payment processing resumed, the operator confirmed the state returned to OK. The final missing-data setting was not recorded. [Inspect the captured alarm condition and state](payment-alarm.png)

Depth answers “how many messages can a worker pick up now?” Age answers “how long has eligible work been waiting?” A separate chart peaked near 27½ minutes of approximate oldest-message age. Standard SQS can exclude repeatedly received messages from that metric. I would use age to investigate a slow consumer and inspect the DLQ separately to find orders that exhausted their retries. [AWS definitions for SQS metrics](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-available-cloudwatch-metrics.html)

### Ten success entries for five order IDs

The report records two groups of payment success entries for orders 018–022. For example, the capture shows order **022** logged at **07:12:53 UTC** and again at **07:25:18 UTC**. Here the cause remains open. A second publication and a redelivery can both produce two entries with the same business ID. This differs from order 017, where five publications were intentional. The workers logged synthetic payments. There was no provider or ledger to verify a charge against.

For a real payment workflow, I would assign a stable ID to each intended charge, pass it as an idempotency key to a provider that supports it, and retain the outcome in a ledger. The decisive test would interrupt the worker after the provider accepts the charge but before the message is deleted. On retry, the worker should reconcile the original charge and record one outcome. Counting successful Lambda invocations would miss the failure that matters to the customer.

## Trade-offs, cost, and production recommendations

- **Scale against the slowest dependency.** One-message batches kept each failure easy to trace. Before increasing batch size or concurrency, I would measure queue age, worker errors, and the downstream service's sustainable rate. Larger batches could reduce invocations per order but require a strategy for individual failures. [Processing SQS batches with Lambda](https://docs.aws.amazon.com/lambda/latest/dg/with-sqs.html)
- **Cost of replay.** Each retry can incur another invocation, queue operation, and set of logs. Before increasing retries I would compare recovery benefit with retry volume and the cost of duplicate downstream work. No cost-per-order figure was measured.

- **Make recovery actionable.** In a production drill I would route the alarm to an owner and monitor the payment DLQ separately. A quiet source queue can mean successful processing or movement of failed work into the DLQ. I would check both queues and reconcile outcomes before declaring recovery.
- **Close out the resources.** Teardown was completed on November 27, 2026. The report records removal of the alarm, mappings, functions, topic, subscriptions, four queues, worker roles, and log groups. Two subscriptions still appeared after topic deletion and were removed separately. A final billing check was unconfirmed.

If I ran this again, I would keep the two failure drills and change the evidence collected before publishing the first event. I would log a synthetic business order ID, a publisher event ID that stays stable across retries, and the SQS message ID and receive count at the worker. That would let me trace one order through publication, delivery, retries, and replay. For order 022, those identifiers would let me compare the two success entries with the producer receipts and distinguish a second publish from another receive of the same message. I would keep payment credentials and customer details out of those logs.

<details>
<summary>Questions for technical review</summary>

- Which policy would you inspect first if inventory received an event and the payment queue received nothing?
- If source depth drops to zero while DLQ depth rises, what happened to the work?
- How would you distinguish two publication attempts from two receives of one SQS message?
- Which order-wait target and downstream capacity limit should drive the alarm and worker concurrency settings?

</details>

## Artifact provenance

The queue and alarm captures come from the implementation report. They show sampled queue depth and alarm state. The cause of the repeated success entries remains unresolved. The SVG and Mermaid views reconstruct the documented design. Service artwork is embedded unchanged. [AWS Architecture Icons, CC BY-ND 2.0](https://github.com/awslabs/aws-icons-for-plantuml/blob/e26e2c05daf8b6bc4c764669fc2be04c314ccb8c/LICENSE)
