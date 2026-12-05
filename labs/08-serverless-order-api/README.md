# Securing a serverless order API from request to database

[Portfolio index](../../README.md)

## Business requirements

Who needs permission to read an order: the caller, the application, or both? I tested that question at two points in a serverless API. API Gateway rejected an unsigned lookup with **403**. A signed lookup reached Lambda, but a temporary deny on its execution role caused the handler to return **500**. Removing that deny restored the lookup to **200**. The caller’s permissions stayed the same throughout the database test.

## Architecture and implementation

[![CloudShell signs the request. API Gateway checks the caller, Lambda validates the request and uses its execution role, and DynamoDB enforces item conditions on writes.](request-path.svg)](request-path.svg)

[Open the full-size request diagram](request-path.svg)

<details>
<summary>View the request path in Mermaid</summary>

```mermaid
flowchart TD
    C["Client with temporary credentials"] -->|Signed request| A["API Gateway HTTP API"]
    A -->|Lambda proxy integration| L["Order handler"]
    L -->|Execution role| D["DynamoDB orders table"]
    A -. 5xx metric .-> M["CloudWatch"]
    L -. Application logs .-> M
```

</details>

The workload was a synchronous API for synthetic orders in Northern Virginia. All four routes used IAM authorization and targeted one Python Lambda through a version 2.0 proxy integration. The table used on-demand capacity and one string partition key. The common operation was looking up an order by ID, so a keyed read served the request without a scan or secondary index.

## Security controls

| Decision | Who or what enforces it? |
| --- | --- |
| May this client invoke the route? | API Gateway checks the SigV4-signed request and the caller's `execute-api:Invoke` permission. The lab used temporary credentials, including a session token. [IAM authorization for HTTP APIs](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-access-control-iam.html) |
| May the gateway invoke the handler? | Lambda's resource-based policy authorizes invocation by API Gateway. In a production review I would inspect the policy's source ARN to verify which API and routes it permits. [Lambda and API Gateway permissions](https://docs.aws.amazon.com/lambda/latest/dg/services-apigateway.html) |
| May the handler change this table? | Lambda assumes its execution role. The recorded policy scoped `GetItem`, `PutItem`, `UpdateItem`, and `DeleteItem` to the orders table. The client did not need direct table access to call the API. |

The table policy example reconstructs the four documented operations and uses a placeholder for the table ARN. [Inspect the execution-role grant](artifacts/table-access.example.json)

## Validation and troubleshooting

### Trace a failed read to the permission that caused it

The client response tells an operator what failed for the user. The Lambda application log tells them how far the request got. In the fault drill, the handler recorded the GET route *before* logging DynamoDB’s `AccessDeniedException`. That sequence is the reason I investigated the execution role. I removed the temporary deny on `dynamodb:GetItem` from that role and repeated the signed read.

| Test | What the client saw, per the implementation report | What a reviewer can verify |
| --- | --- | --- |
| Unsigned GET | 403 | The report records rejection by API Gateway. The supplied export contains Lambda application events only. |
| First signed fault and retest | 500, then 200 | On November 30, `request-17` logged the denial at 01:09:25 UTC. In `request-18`, the handler retrieved order 001 at 01:13:16 UTC. |
| Repeated fault for the alarm drill | 500, then 200 | `request-19` logged another denial at 02:10:41 UTC. In `request-20`, order 001 was retrieved at 02:16:13 UTC. |

The two supplied exports are identical. The sanitized file preserves all **38 events across 20 Lambda invocations**, including timestamps and messages. Local request labels replace invocation IDs and group each route entry with its outcome when one was logged. The times above mark separate test requests. No client recovery interval was timed. [Inspect the sanitized application events](application-events.json)

### Why monitor at the gateway?

The handler caught the database exception and returned an HTTP response. Lambda could therefore finish the invocation normally while the customer saw a server error. I alarmed on the API Gateway **5xx sum reaching one in a one-minute period**. The CloudWatch capture below shows the metric reaching the threshold while the alarm still displayed *Insufficient data*. The implementation report records the later ALARM and return to OK. No notification action was configured. [HTTP API metrics](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-metrics.html) · [Lambda invocation metrics](https://docs.aws.amazon.com/lambda/latest/dg/monitoring-metrics-types.html)

[![CloudWatch API Gateway 5xx metric reaching one. The visible alarm details show a one-minute threshold and the state Insufficient data.](api-error-alarm.png)](api-error-alarm.png)

### Follow one order through the write rules

Order 003 provides a second trace. The handler mapped the route parameter `orderId` to the case-sensitive DynamoDB key `orderID`. It used a conditional put to prevent a duplicate create and conditional updates and deletes to require an existing item. DynamoDB evaluates a condition during the write, closing the gap that a separate read-before-write check would leave. [DynamoDB conditional writes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html)

| Operation | Reported client result | Application evidence |
| --- | --- | --- |
| Create and retrieve order 003 | POST returned 201. GET returned 200. | `request-09` logged creation and `request-10` logged retrieval of the same order. The handler contract specifies a strongly consistent keyed read. |
| Update it, then try a duplicate create | PUT returned 200 and changed the status to SHIPPED. POST returned 409. | `request-11` logged the update. `request-12` logged a failed condition on POST. The updated status value comes from the report. |
| Delete it, then read it again | DELETE returned 200. The subsequent GET returned 404. | `request-13` logged deletion. `request-14` contains only the GET route entry, so the report supplies the missing-order outcome. |
| Submit invalid input or update a missing order | A negative amount returned 400. A PUT for a missing order returned 404. | `request-15` logged the positive-amount validation warning. `request-16` logged a failed condition on PUT. |

The same DynamoDB exception appears on the duplicate POST and the missing-item PUT. On create, the client wants a key to be unused. On update, it wants the key to exist. That difference in intent explains why the API returned 409 for one and 404 for the other. The original handler source was unavailable; the behavior above is grounded in the report and exported events.

## Trade-offs, cost, and production recommendations

- **Freshness and cost.** A strongly consistent read let the client see a completed write on its next lookup. I would ask which callers actually need that guarantee. Eventually consistent point reads cost less when a short delay is acceptable. On-demand capacity fit the unknown request volume. No load or cost benchmark was recorded. [DynamoDB read consistency](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html)
- **Integrity under concurrent edits.** Checking that an order exists prevents an update from silently creating it. Two users can still edit the same existing order. If lost updates matter, I would introduce a version attribute, condition each update on the version the client read, and test two concurrent edits.
- **Recovery and teardown.** The permission drill demonstrated recovery from a configuration fault. Restoring lost table data would require its own backup and restore test. I completed teardown. The documented resource checks found the log group still present after the other lab resources were removed. I then confirmed its deletion. The report ends before a final empty log-group query.

**What I would test next.** The gateway can admit a caller to the orders route, and the execution role can read the table. Neither decision establishes ownership of a particular order. For a customer-facing version I would derive the customer identity from the authenticated caller and enforce it during order access. My acceptance test would use two synthetic customers with permission to invoke the same route. Each should be able to retrieve their own order, and neither should receive the other customer’s order data or be able to change it. I would retain the client response and correlated gateway and handler records for each case. That would extend the lab from verifying service permissions to demonstrating customer isolation.

<details>
<summary>Questions for technical review</summary>

- An unsigned GET and a signed GET both fail. Which evidence tells you whether Lambda ran?
- Why does a conditional create protect against duplicate keys, while an existence check on update still permits lost edits?
- Which callers require a strongly consistent read after an update?
- What client-visible failure should page an operator, and which log would help diagnose it?

</details>

## Artifact provenance

The JSON is a sanitized derivative of one export supplied in two identical files. It preserves 38 events and their request groupings. The alarm image is a crop of a supplied capture. HTTP outcomes come from the report. The SVG and Mermaid views reconstruct the documented design. Service artwork is embedded unchanged. [AWS Architecture Icons, CC BY-ND 2.0](https://github.com/awslabs/aws-icons-for-plantuml/blob/e26e2c05daf8b6bc4c764669fc2be04c314ccb8c/LICENSE)
