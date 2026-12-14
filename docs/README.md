# Demo architecture and course evidence

The three journal pages read the selected local SQLite database. Each expense can have a user-corrected category. Rules calculate balances and budgets from integer cents. The simulator generates independent synthetic partitions and never accepts the ledger database as an input.

| Course component | Where to inspect it |
| --- | --- |
| Federated coordination and non-IID training | Open 训练实验室. Use the same seed and settings to compare FedAvg and FedProx, and compare IID with non-IID. |
| Device profiles, scheduling, and reliability | Switch between random and adaptive selection. Inspect per-round selection, completed updates, failures, and simulated duration. Each phone, tablet or PC has its own resource profile. |
| Model compression | Expand FP32 与 INT8 推理对比 in a completed experiment. Size and inference latency are measured on the host CPU. Device response times and energy are simulated. |
| Privacy budgeting | Enable DP-SGD in the lab. The per-client accountant forecasts the next participation cost and skips clients above budget. Real ledgers stay local in both modes. |
| Two advanced features | Adaptive scheduling and a dashboard that updates as each round finishes. |
| From training to a receipt | Select an experiment in the lab and choose 用于消费识别. On 消费, preview the INT8 prediction for a merchant and purchase in Chinese or English, review the category and save. The receipt links back to that experiment. Models from the original English corpus remain usable for English receipts. |
| Evaluating the benefit of federation | Each independent client starts from the same initial weights and replays its completed local fits without aggregation. The lab compares the mean across all 24 clients with the global model on the same synthetic test transactions and held-out merchants. The reviewed, accepted and corrected counts are separate observations from the selected ledger. |
| From a receipt to a plan | In 用钱计划, enable 参考我的餐饮小票. The outing estimate uses the median amount of receipts confirmed as dining over the preceding 30 days including today, with one purchase per traveler. The guide records the sample count and how many receipts had a federated suggestion. |
| Application demonstration | Add or reconcile savings, edit a receipt, inspect spending, and generate and save a budgeted outing. Income and transfers in the spending ledger never automatically change savings. |

## Secure aggregation and recovery

Each simulated client trains locally and splits its fixed-point sample-weighted parameters and sample count over the unsigned 64-bit ring. Two separate collector subprocesses each receive one share over a local pipe. A client that uploads only one share is excluded from both sums. The simulation harness seals both collectors with the same completed cohort, once per round. Below quorum it releases no model. The coordinator decodes the mean from the two cohort sums. The tests compare the result with ordinary weighted averaging and exercise partial uploads. A completed private fit consumes budget even when the server cannot aggregate.

This simulation assumes honest clients, a trusted host and harness, private authenticated logical channels, and two honest-but-curious collectors that do not collude. Client and coordinator roles share one host process; this is a protocol demonstration, not process isolation from the host. Participation, timing, inclusion and the aggregate are visible. Transport authentication, malicious input verification and protection from colluding collectors remain deployment work. The gallery in the app uses synthetic records. Publishing several DP runs on overlapping real data would require composing their privacy spending.

A committed round checkpoint includes global parameters, battery, participation history, local work, privacy accountant histories and monitoring rows. An exclusive run lock prevents concurrent resumes. For non-private training the RNG is restored; private runs draw new randomness on resume. If a process dies after private work may have begun but before accounting commits, the run refuses to resume. Collectors acknowledge identical retries without adding them twice, reject conflicting duplicates, and reject stale share messages from closed rounds. Synchronous pipe ordering and collector reset discard partial shares at the round boundary; there are no asynchronous model updates.

## Planning data

Outing guides are assembled locally from a small curated route catalogue, user preferences and spending envelopes. The interface and exported guides include official information links where available. Map links open the corresponding search only on request. Program times and spending allocations are suggested plans, not verified opening times or quoted merchant prices. The local funding planner first protects recorded reserves. It checks how many days cash can cover, how much must be saved each month for a deadline, or how much an affordable debt payment could save in interest. For a horizon over five years, the user can opt into a diversified investment illustration with an explicit amount at risk. The optional term-deposit calculator uses an entered rate. The investment comparison illustrates principal and hypothetical losses.
