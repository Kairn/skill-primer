## Tensor Parallelism

When serving large models (100B+ parameters), especially at scale with high batch sizes, a single GPU is almost never sufficient:
* Even the most powerful GPUs today (e.g. B200) does not have enough VRAM to store weights of a frontier model (let alone KV cache of large sequences).
* The memory bandwidth and compute capacity on a single GPU are far too low for production traffic to meet typical latency requirements.

The standard solution is tensor parallelism (TP), where the model is split (column-wise per tensor) across multiple GPUs and each inference request is distributively processed in parallel. Intuitively, TP is analogous to building a single large GPU from multiple smaller ones with some overhead. A standard node (e.g. Nvidia HGX) features 8 GPUs with full mesh inter-connectivity via NVLink/NVSwitch for ultra fast data transfer.

The main overhead of TP is the all-reduce data synchronization at each layer: combining the partial results of matrix multiplications shared to GPU instances. For attention, weights are sharded along the head dimension with each GPU responsible for computing attention for a portion of the query heads, and **KV cache is also distributed this way to minimize communication** (i.e. only sync at output layer). All-reduce makes it impractical to communicate over slower bridges (e.g. infiniband or ethernet), and TP is almost always intra-node over the same NVLink domain.

## Expert Parallelism
