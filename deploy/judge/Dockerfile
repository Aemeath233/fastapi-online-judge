# 判题镜像：固定 go-judge v1.14.0 + Ubuntu 24.04 自带 g++ 13.3.0 / Python 3.12.3。
# 所有编译与运行均在 go-judge 受限环境中执行；本镜像只提供工具链与沙箱根文件系统。
FROM ubuntu:24.04

ARG GO_JUDGE_VERSION=1.14.0
ARG GO_JUDGE_SHA256=b49c711f22dfce6c2d3620ff71eb9bc284de5d474ffe73b286b7ede64d72c634

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl g++ python3 openjdk-21-jdk-headless \
    && rm -rf /var/lib/apt/lists/*

# 固定版本二进制并按官方 checksums.txt 校验
RUN curl -fsSL -o /usr/local/bin/go-judge \
        "https://github.com/criyle/go-judge/releases/download/v${GO_JUDGE_VERSION}/go-judge_${GO_JUDGE_VERSION}_linux_amd64" \
    && echo "${GO_JUDGE_SHA256}  /usr/local/bin/go-judge" | sha256sum -c - \
    && chmod 0755 /usr/local/bin/go-judge

COPY mount.yaml /judge/mount.yaml
WORKDIR /judge

EXPOSE 5050
ENTRYPOINT ["/usr/local/bin/go-judge"]
CMD ["-http-addr=0.0.0.0:5050", "-mount-conf=/judge/mount.yaml", "-no-fallback", "-parallelism=2"]
