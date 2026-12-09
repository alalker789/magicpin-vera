# Deployment Quick Guide (Render)

## 1. Push project to GitHub

Create a GitHub repository and push the entire project folder.

## 2. Create a Render Web Service

1. Open [Render](https://render.com/).
2. Select **New + → Web Service**.
3. Connect your GitHub repository.

## 3. Configure the service

Use these settings:

- **Runtime:** Python
- **Build Command:**
  ```bash
  pip install -r requirements.txt