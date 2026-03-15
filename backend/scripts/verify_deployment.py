import requests
import sys

def verify_deployment(base_url):
    print(f"🚀 Starting deployment verification for: {base_url}")
    
    # 1. Health Check
    try:
        resp = requests.get(f"{base_url}/health")
        if resp.status_code == 200 and resp.json().get("status") == "ok":
            print("✅ Health Check: PASSED")
        else:
            print(f"❌ Health Check: FAILED (Status: {resp.status_code}, Body: {resp.text})")
    except Exception as e:
        print(f"❌ Health Check: ERROR ({e})")

    # 2. Docs Availability
    try:
        resp = requests.get(f"{base_url}/docs")
        if resp.status_code == 200:
            print("✅ API Documentation: PASSED")
        else:
            print(f"❌ API Documentation: FAILED (Status: {resp.status_code})")
    except Exception as e:
        print(f"❌ API Documentation: ERROR ({e})")

    # 3. Chat Endpoint Responsiveness (expect 401 since no token)
    try:
        resp = requests.post(f"{base_url}/api/v1/chat", json={"messages": []})
        if resp.status_code in [401, 400]:
            print(f"✅ Chat Endpoint Responsive: PASSED (Handling Auth/Payload: {resp.status_code})")
        else:
            print(f"❌ Chat Endpoint: UNEXPECTED RESPONSE (Status: {resp.status_code})")
    except Exception as e:
        print(f"❌ Chat Endpoint: ERROR ({e})")

    # 4. CORS Headers
    try:
        resp = requests.options(f"{base_url}/health", headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET"
        })
        if "Access-Control-Allow-Origin" in resp.headers:
            print(f"✅ CORS Configuration: PASSED (Origin: {resp.headers.get('Access-Control-Allow-Origin')})")
        else:
            print("❌ CORS Configuration: FAILED (No CORS headers found)")
    except Exception as e:
        print(f"❌ CORS Configuration: ERROR ({e})")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python verify_deployment.py <DEPLOYED_BACKEND_URL>")
        sys.exit(1)
    
    verify_deployment(sys.argv[1].rstrip('/'))
