## Tensor Parallelism

When serving large models (100B+ parameters), especially at scale with high batch sizes, a single GPU is almost never sufficient:
* Even the most powerful GPUs today (e.g. B200) does not have enough VRAM to store weights of a frontier model (let alone KV cache of long sequences).
* The memory bandwidth and compute capacity on a single GPU are far too low for production traffic to meet typical latency requirements.

The standard solution is **tensor parallelism (TP), where the model is split (column-wise per tensor) across multiple GPUs and each inference request is distributively processed in parallel**. Intuitively, TP is analogous to building a single large GPU from multiple smaller ones with some overhead. A standard node (e.g. Nvidia HGX) features 8 GPUs with full mesh inter-connectivity via NVLink/NVSwitch for ultra fast data transfer.

The main overhead of TP is the all-reduce data synchronization at each layer: combining the partial results of matrix multiplications sharded to GPU instances. For attention, weights are divided along the head dimension with each GPU responsible for computing attention for a portion of the query heads, and **KV cache is also distributed this way to minimize communication** (i.e. only sync at output layer). All-reduce makes it impractical to communicate over slower bridges (e.g. infiniband or ethernet), and TP is almost always intra-node over the same NVLink domain.

## Expert Parallelism

In MoE models, instead of splitting individual tensors, each GPU can hold a subset of full experts of the FFN layers which is known as expert parallelism (EP). EP is used to address weaknesses inherent to TP:
* Pure TP can lead to small slices of weight matrices which is less efficient to operate due to lower arithmetic intensity. EP doesn't divide expert matrices and keeps tensor cores saturated with larger and squarer matrix multiplications.
* All-reduce in TP requires synchronization of all GPUs, whereas EP does point-to-point routing and scatter and gather of data which not only yields lower overall communications but allows scaling beyond a single node (NVLink domain).

However, EP can sometimes still lose to TP due to load imbalance of experts especially with lower traffic volumes. EP also cannot be applied to attention, and mature inference systems typically employ a hybrid of TP and EP for attention and FFN respectively. Another popular technique for attention is known as **data parallelism (DP) where GPUs hold the complete attention weight matrices (replicated), and they process distinct user requests thus dividing KV cache naturally by requests** rather than by KV heads. The biggest advantage of DP is that no communication is needed for attention as each GPU works independently. The hybrid of DP + EP works well for large inference services.
