#!/bin/bash
# 確認用 API（--port 8011）だけを止める。本番 8000 には触れない
pkill -f 'uvicorn api.server:app --host 127.0.0.1 --port 8011' && echo stopped || echo none
