<!-- coderabbit-ai-generated:v1 -->

# Docker vector search

From the repository root, with Docker running:

~~~sh
docker build -t portfolio-vector-demo -f demos/docker/Dockerfile demos/vector-retrieval
docker run --rm portfolio-vector-demo
docker run --rm portfolio-vector-demo 0 0 1
~~~

The container runs the [vector search demo](../vector-retrieval/README.md) as the unprivileged `node` user. The default query ranks `refund-policy` first; the custom query ranks `password-reset` first. Building pulls a Node base image. Running the demo makes no network requests.
