# Stage 1: Build
FROM node:18-alpine AS builder
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Stage 2: Serve with nginx
FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
# The nginx entrypoint renders /etc/nginx/templates/*.template into /etc/nginx/conf.d with
# the environment substituted, so the API host is deployment configuration rather than a
# baked-in compose service name.
COPY nginx.conf /etc/nginx/templates/default.conf.template
ENV API_UPSTREAM=http://api:8000
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
