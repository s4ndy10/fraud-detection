# Optional separate static frontend server, not a proposed detection microservice.
# Root build context. Production TLS/auth belongs at trusted ingress.
FROM nginxinc/nginx-unprivileged:1.28-alpine
ARG VERSION=sample
ARG REVISION=unknown
ARG BUILD_DATE=unknown
LABEL org.opencontainers.image.title="Fraud static console sample" \
      org.opencontainers.image.version=$VERSION \
      org.opencontainers.image.revision=$REVISION \
      org.opencontainers.image.created=$BUILD_DATE
COPY frontend/ /usr/share/nginx/html/
COPY samples/docker/frontend.conf /etc/nginx/conf.d/default.conf
USER 101
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
