# Reproducing the comparison suite

Run `python experiments/evaluate.py NEW_DIRECTORY` with the project environment from the source root. The evaluation keeps the total synthetic corpus fixed and varies the number of client partitions. Eight-round privacy comparisons share seed, scheduler, availability and model settings. DP noise uses fresh randomness. The 30-round scheduler comparison uses three seeds and permits different local workloads. The final report identifies the run for each figure. Use `experiments/infer.py` to verify either exported model in a fresh process.
