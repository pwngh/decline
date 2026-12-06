FROM node:22-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694

WORKDIR /app
COPY package.json LICENSE THIRD_PARTY_NOTICES.md ./
COPY api/ api/
COPY clients/javascript/ clients/javascript/
COPY clients/operations.json clients/customer-text.json clients/decision-context.json clients/
COPY contracts/entry.schema.json contracts/decision.schema.json contracts/
COPY data/catalog.json data/
COPY licenses/ licenses/
ENV HOST=0.0.0.0
USER node
EXPOSE 3000
CMD ["node", "api/server.mjs"]
