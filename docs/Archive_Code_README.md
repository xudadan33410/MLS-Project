# Pocket Journal source code

From this directory, open the [setup instructions](../README.md) to create the Python 3.11 environment and install dependencies. The [technical report](../FinalReport.pdf) describes the experiments; the [six-slide overview](../FinalPresentation.pdf) presents the main results.

After setup, run these commands from `code/` with the environment active:

```sh
python experiments/infer.py ../models "JadeBowl lunch" --memory 48
python experiments/infer.py ../models "JadeBowl lunch" --memory 200
python experiments/run.py --secure --dp --rounds 2
python -m unittest discover -s tests -v
python -m streamlit run app/main.py --server.port 8501
```

The first two commands load the packaged INT8 and FP32 models, respectively. The training command creates a new run under `outputs/`. The archived 30-round model used secure aggregation with differential privacy off. See the [model configuration](../models/origin.json), [eight-round DP experiment](../results/runs/privacy-on/summary.json) and [architecture notes](docs/README.md).
