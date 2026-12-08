FROM alpine:3.19

RUN apk add --no-cache curl unzip \
    && curl -sSL https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.zip \
    -o /tmp/ngrok.zip \
    && unzip /tmp/ngrok.zip -d /usr/local/bin/ \
    && chmod +x /usr/local/bin/ngrok \
    && rm /tmp/ngrok.zip \
    && apk del curl unzip

ENTRYPOINT ["ngrok"]
