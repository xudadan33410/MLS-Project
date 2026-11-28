# Where's My Money?

This course project explores how phones, tablets, and PCs can jointly
train a model to categorize expenses while keeping transaction records
on each device. The experiments will use simulated devices and synthetic
transaction data.

## Repository layout

| Directory | Purpose |
| --- | --- |
| `app/` | Local finance interface and training dashboard |
| `src/mls/data/` | Synthetic transaction generation and client data partitions |
| `src/mls/models/` | Transaction classifier and inference quantization |
| `src/mls/federated/` | Client training, coordination, and aggregation |
| `src/mls/privacy/` | Differential privacy and secure aggregation |
| `src/mls/devices/` | Simulated device profiles and resource-aware scheduling |
| `experiments/` | Reproducible experiments and baseline comparisons |
| `tests/` | Automated checks |
| `docs/` | Architecture, evaluation, and setup notes |

This initial scaffold defines the project layout. Implementation and experiment results will follow.
