FROM node:24-bookworm-slim
WORKDIR /demo
COPY search.mjs ./
RUN chmod 0444 search.mjs
USER node
ENTRYPOINT ["node", "search.mjs"]
