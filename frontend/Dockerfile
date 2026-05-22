FROM node:22-bookworm-slim

WORKDIR /app

# Dependency install layer — cached on lockfile + manifest content. Tilt's
# sync watcher only touches src/ and public/, so this layer stays warm
# across most code changes.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .

EXPOSE 5173

# Overridable via Pod-spec command:; the k8s frontend Deployment sets it
# explicitly so this default is only used for bare `docker run` debugging.
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
