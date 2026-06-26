# OptionPilot web (Next.js) image.
FROM node:22-slim AS base
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

# Install workspace deps. The web app is self-contained under apps/web.
COPY apps/web/package.json apps/web/package-lock.json* ./
RUN npm install

COPY apps/web ./

EXPOSE 3000

# Dev server is fine for the local research tool; build+start for production.
CMD ["npm", "run", "dev"]
