# SFT monitor training on the GPU machine (docs/sft.md). Built there by docker/train/run.sh on top of
# the vLLM image it already holds (torch 2.14 + cu132, transformers 5.25), so nothing large is pulled.
FROM vllm/vllm-openai:v0.35.0
RUN pip install --no-cache-dir peft mlflow-skinny==3.18.1 scikit-learn
ENTRYPOINT ["python3"]
