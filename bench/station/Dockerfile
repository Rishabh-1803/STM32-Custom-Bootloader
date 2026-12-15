FROM python:3.13-slim
RUN python -m pip install --no-cache-dir 'cryptography>=44,<49'
WORKDIR /opt/f411/tools
COPY tools/offline_station.py tools/release_registry.py tools/release_station.py tools/sign_image.py tools/verify_recovery.py ./
COPY Bootloader/Core/Inc/bench_public_key.h /opt/f411/Bootloader/Core/Inc/
USER 10001:10001
ENTRYPOINT ["python", "-B", "offline_station.py"]
