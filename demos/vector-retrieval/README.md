<!-- coderabbit-ai-generated:v1 -->

# Vector retrieval with cosine similarity

Run from the repository root with Node 24:

~~~sh
node demos/vector-retrieval/search.mjs
node demos/vector-retrieval/search.mjs 0 0 1
~~~

The demo compares a three dimensional query vector with three synthetic document vectors and returns the two closest by cosine similarity. The first run ranks `refund-policy` first; the second ranks `password-reset` first. The vectors are hand-authored, so there is no embedding model or vector database to install.
