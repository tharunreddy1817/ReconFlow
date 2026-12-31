# Private Cloud Deployment

ReconFlow supports containerized deployment using Docker.

## Verified Environment

| Component | Configuration |
|---|---|
| Platform | Microsoft Azure |
| VM | Standard_B2as_v2 |
| Operating system | Ubuntu 24.04 LTS |
| CPU | 2 vCPUs, x86-64 |
| RAM | 8 GiB |
| Python | 3.11.18 |
| PyTorch | 2.16.0+cpu |
| Docker image | 4.99 GB |

## Build

From the committed project source:

```bash
sudo docker build -t reconflow:day16 .
```

## Initial Container Setup

Run only when creating a new container:

```bash
sudo docker run -d \
  --name reconflow-demo \
  --init \
  --memory 6g \
  --cpus 2 \
  --shm-size 1g \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --restart unless-stopped \
  -p 127.0.0.1:8501:8501 \
  -v reconflow-demo-data:/app/data \
  reconflow:day16
```

## Access

Establish an authenticated SSH tunnel from PowerShell:

```powershell
ssh -i "$key" -N -L 127.0.0.1:8516:127.0.0.1:8501 "azureuser@$vmIp"
```

Open http://127.0.0.1:8516 in a browser.

## Persistent Storage

The Docker volume `reconflow-demo-data` stores the isolated
demonstration database and application data.

The original local database is not transferred to Azure.

## Health Verification

```bash
sudo docker ps
sudo docker logs --tail 50 reconflow-demo
curl -fsS http://127.0.0.1:8501/_stcore/health
```

## Verification Results

- Backend and dashboard connectivity verified.
- Synthetic database initialization successful.
- Document ingestion and OCR smoke tests passed.
- Offline investigations and human reviews verified.
- SQLite integrity and foreign key checks passed.
- Container restart and health recovery verified.
- No live LLM credentials supplied.

## Security

- SSH access restricted to an authorized source IP.
- Dashboard port bound to the VM loopback interface.
- Backend not exposed publicly.
- Container runs as a non-root user.
- Linux capabilities dropped.
- CPU and memory limits enforced.
- Dependency auditing remains enabled.

## Limitations

This is a private demonstration deployment, not a
production financial system.

Public deployment remains blocked pending resolution
of CVE-2026-137940 and security verification.

Investigations use scripted offline provider responses.
All demonstration records use synthetic data.

## Cost Management

Azure for Students credits fund the deployment.

Deallocate the Azure VM when it is not in use.
Storage and networking charges may continue.