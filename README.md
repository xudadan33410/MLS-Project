# Where's My Money?

This course project explores how phones, tablets, and PCs can jointly
train a model to categorize expenses while keeping transaction records
on each device. The experiments use simulated devices and synthetic
transaction data.

## Run the local demo

Use Python 3.11 and run these commands from the project root:

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app/main.py --server.port 8501
```

Open <http://127.0.0.1:8501>. On later starts only the last command is needed.

- **存钱** records individual deposits, reconciles the current balance, graphs daily totals and tracks a named savings goal. The example ledger and personal ledger are independent.
- **消费** runs the deployed classifier locally on Chinese or English merchant and purchase text. Select **识别类别** to preview a suggestion. Accept it or select another category, then choose **确认记录这笔消费**. The saved receipt retains the suggestion and its training run. Keyword suggestions are labeled separately. Monthly charts use the final category.
- **用钱计划** calculates available savings after reserves. The planner adapts to four needs: ready cash, a dated savings target, paying down a debt, and long-term accumulation. It shows funding gaps, monthly savings or repayment amounts and optional deposit or investment illustrations based on the user's inputs. It also generates budgeted local itineraries from a destination or food preference. Saved plans stay in the selected ledger. Itineraries can be exported; map searches open only when clicked.
- **训练实验室** trains the classifier with Flower, compares it with independent device models on the same held-out purchases, and shows device participation, privacy budgets and quantization benchmarks. Select **用于消费识别** to use an experiment in the current session. A saved federated receipt links back to its experiment and the selected ledger's review counts. The `v1` snapshot includes the bilingual checkpoint `fedavg-random-42-f0d342a3` for immediate use.

SQLite ledgers live in `data/local/` and stay on the device. Training reads only synthetic records and writes each run to its own directory under `outputs/`. The `v1` snapshot includes three completed synthetic runs with their weights, configuration and metrics. Git ignores newly generated run directories. The demo listens on the loopback interface by default.

## Validation

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python experiments/run.py --rounds 30
.venv/bin/python experiments/run.py --method fedprox --scheduler adaptive --dp --rounds 2
```

The simulation profiles three equal groups of phones, tablets and PCs. PyTorch trains real client models on synthetic records; online status, bandwidth, latency, energy and elapsed device time are simulated. Secure mode splits weighted updates between two non-colluding collector subprocesses. DP mode uses Opacus clipping, Gaussian noise and per-client RDP accounting at delta 1e-5. See [architecture and threat model](docs/README.md) for assumptions.

## Final project verification

Supported development host: Python 3.11 on macOS or Linux (POSIX file locking), CPU PyTorch with QNNPACK or an x86 quantization backend. Create an environment with the pinned requirements above. On Windows use a Linux environment. No GPU, dataset download or API keys are needed after package installation. Compare floating-point metrics and counts; DP noise and wall-clock latency vary. Only load trusted model/checkpoint files.

From the source root with the environment active:

```sh
python -m unittest discover -s tests -v
python experiments/run.py --rounds 3 --secure --dp
python experiments/run.py --rounds 3 --secure --stop-after 1
# Substitute the directory printed by the preceding command:
python experiments/run.py --resume outputs/YOUR_RUN
python experiments/evaluate.py /tmp/pocket-journal-new-results
```

The last command requires a new destination. It builds 13 comparisons, traces, two inference graphs, monitoring and recovery proof. Inspect the completed demonstration in the repository under `evidence/`; the submission ZIP provides `results/` and `models/` at its root. Within the repository run `python experiments/infer.py evidence/models "JadeBowl lunch" --memory 48` from the source root. The ZIP has its own quick start. INT8 initialization picks an available CPU backend; a CPU lacking quantized kernels can use FP32 with a 200 MiB profile and battery above 20%. The fallback demonstrates FP32 only.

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

The final report and audience slides are at the root of this branch. Generate a fresh review archive with `python experiments/package.py dist/PocketJournal_LocalReview.zip`. See [the archive quick start](docs/Archive_README.md). For the academic references, methods and limitations, see [the report](FinalReport.pdf). The project uses the individual submission track.
