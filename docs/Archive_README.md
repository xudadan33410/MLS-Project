# Where's My Money? | Individual federated edge project

Read **FinalReport.pdf** for the engineering study and **FinalPresentation.pdf** for the six-slide audience overview. This package runs a comprehensive simulation with synthetic bilingual receipts, three hardware tiers and two independent local sum collectors. It includes a trained model for immediate CPU inference.

## Run from a freshly extracted directory

Python 3.11 on macOS or Linux; on Windows use WSL. The archived run used Apple silicon, Python 3.11.16 and a single training thread. See `results/environment.json`. Install the pinned dependencies once:

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r code/requirements.txt
python code/experiments/infer.py models "JadeBowl lunch" --memory 48
python code/experiments/infer.py models "JadeBowl lunch" --memory 200
cd code
python experiments/run.py --secure --dp --rounds 2
python -m unittest discover -s tests -v
python -m streamlit run app/main.py --server.port 8501
```

On the audited Mac, a restricted sandbox occasionally denied OpenMP shared-memory initialization (error 179). Run from a regular local terminal with shared-memory access. The complete test suite passed in that environment.

The two inference commands should select INT8 and FP32 respectively and classify this example as dining (餐饮). Use a CPU PyTorch distribution with a supported quantization engine. A higher-memory profile permits FP32 if the host cannot execute INT8. The journal at http://127.0.0.1:8501 opens in Chinese. Open 训练实验室 (training lab), select a run and choose 用于消费识别 (use this model); on 消费 (spending) enter a merchant and purpose, preview and confirm a category. The ledger is stored only on the host. The training commands read synthetic records.

## Reproduce evidence

From `code/`, run `python experiments/evaluate.py ../new-evaluation` to recreate the full comparison matrix in a fresh destination. Secure shares and DP noise draw fresh randomness. Non-private model outcomes are reproducible on the tested stack; elapsed time and private accuracy can vary. Run `python experiments/run.py --secure --rounds 3 --stop-after 1` then `python experiments/run.py --resume outputs/NAME_PRINTED_BY_FIRST_COMMAND` to test recovery. Interrupted private work whose budget cannot be determined is refused.

| Question | Files |
| --- | --- |
| Which model improves on an independent device? | `results/runs/random-42/summary.json` and its round traces |
| What changes with policy, DP or scale? | `results/dashboard.json` and the 13 named directories in `results/runs/` |
| What happened on individual devices? | Per-run `clients.json`, `rounds.jsonl` and `deployment.json` when a model was produced |
| What happens when a client or training process disappears? | `results/runs/dropout/`, `results/reliability.json`, `code/tests/test_edge_protocol.py` |
| Can I load the models? | `models/FP32.pt`, `models/INT8.pt`, `models/classifier.pt`, metadata and source run configuration |
| What are the model inputs? | `code/src/mls/data/transactions.py` generates representative samples and partitions; `code/src/mls/models/classifier.py` implements the versioned feature encoder |

Treat model/checkpoint files as trusted artifacts. Measurements on physical phones, a real network, and a user study remain outside the evidence. See report sections 4 and 8 for trust assumptions and deployment limits.
