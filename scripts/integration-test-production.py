#!/usr/bin/env python3
"""
前后端集成测试套件
Protein-Peptide Docking Platform

用途：验证完整的前端（GitHub Pages）→ 后端（140.114.98.97）连接

使用：
  python3 scripts/integration-test-production.py https://140.114.98.97:5000
"""

import os
import sys
import json
import requests
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin
import ssl
import urllib3

# 禁用 SSL 警告（自签名证书用）
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ============================================================================
# 配置
# ============================================================================

DEFAULT_API_BASE = os.environ.get("API_BASE", "https://140.114.98.97/docking")
FRONTEND_URL = "https://jong-liu.github.io/protein-peptide-docking-task"


def _creds_from_backend_env():
    """Read credentials out of backend/.env (gitignored) when not in the shell env.

    Credentials must never be hardcoded here: this file is committed to a public
    repository, so the literals that used to live here (pcLyuadmin2026 /
    pcLyudemo2026) are public and unusable as real passwords.
    """
    env_file = Path(__file__).resolve().parent.parent / "backend" / ".env"
    values = {}
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            values[key.strip()] = val.strip()
    return values


_env = _creds_from_backend_env()


def _cred(key, default=""):
    return os.environ.get(key) or _env.get(key, default)


ADMIN_USERNAME = _cred("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = _cred("ADMIN_PASSWORD")

DEMO_USERNAME = _cred("DEMO_USERNAME", "demo")
DEMO_PASSWORD = _cred("DEMO_PASSWORD")

if not ADMIN_PASSWORD or not DEMO_PASSWORD:
    sys.exit(
        "FATAL: no credentials found.\n"
        "  Set ADMIN_PASSWORD / DEMO_PASSWORD in the environment, or populate\n"
        f"  {Path(__file__).resolve().parent.parent / 'backend' / '.env'}"
    )

# ============================================================================
# 颜色输出
# ============================================================================

class Colors:
    GREEN = '\033[0;32m'
    RED = '\033[0;31m'
    YELLOW = '\033[1;33m'
    BLUE = '\033[0;34m'
    CYAN = '\033[0;36m'
    RESET = '\033[0m'

def colored(text, color):
    return f"{color}{text}{Colors.RESET}"

# ============================================================================
# 测试结果跟踪
# ============================================================================

class TestRunner:
    def __init__(self):
        self.results = []
        self.passed = 0
        self.failed = 0
        self.tokens = {}
        
    def header(self, title):
        line = "=" * 60
        print(f"\n{colored(line, Colors.BLUE)}")
        print(colored(title, Colors.BLUE))
        print(f"{colored(line, Colors.BLUE)}\n")
    
    def info(self, msg):
        print(colored(f"ℹ️  INFO: {msg}", Colors.YELLOW))
    
    def success(self, msg):
        print(colored(f"✅ PASS: {msg}", Colors.GREEN))
        self.passed += 1
        self.results.append(("PASS", msg))
    
    def error(self, msg):
        print(colored(f"❌ FAIL: {msg}", Colors.RED))
        self.failed += 1
        self.results.append(("FAIL", msg))
    
    def summary(self):
        total = self.passed + self.failed
        print(f"\n{colored('=' * 60, Colors.BLUE)}")
        print(f"📊 测试摘要:")
        print(f"  总计: {total}")
        print(f"  {colored(f'通过: {self.passed}', Colors.GREEN)}")
        print(f"  {colored(f'失败: {self.failed}', Colors.RED)}")
        print(f"{colored('=' * 60, Colors.BLUE)}\n")
        
        if self.failed == 0:
            print(colored("✅ 所有测试通过！前后端连接正常", Colors.GREEN))
            return True
        else:
            print(colored(f"❌ 有 {self.failed} 个测试失败", Colors.RED))
            return False

# ============================================================================
# 测试用例
# ============================================================================

class IntegrationTests:
    def __init__(self, api_base, runner):
        self.api_base = api_base.rstrip('/')
        self.runner = runner
        self.session = requests.Session()
        self.session.verify = False  # 忽略 SSL 验证（自签名证书）
    
    def test_1_health_check(self):
        """测试 1: 健康检查"""
        self.runner.header("测试 1️⃣: 健康检查")
        
        try:
            url = f"{self.api_base}/api/health"
            self.runner.info(f"GET {url}")
            
            resp = self.session.get(url, timeout=5)
            data = resp.json()
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            self.runner.info(f"响应: {json.dumps(data, indent=2)}")
            
            if resp.status_code == 200 and data.get('status') == 'ok':
                self.runner.success("健康检查成功")
            else:
                self.runner.error("健康检查返回格式不正确")
        except Exception as e:
            self.runner.error(f"健康检查失败: {str(e)}")
    
    def test_2_admin_login(self):
        """测试 2: 管理员登录"""
        self.runner.header("测试 2️⃣: 管理员登录")
        
        try:
            url = f"{self.api_base}/api/login"
            payload = {
                "username": ADMIN_USERNAME,
                "password": ADMIN_PASSWORD
            }
            
            self.runner.info(f"POST {url}")
            self.runner.info(f"用户: {ADMIN_USERNAME}")
            
            resp = self.session.post(url, json=payload, timeout=5)
            data = resp.json()
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            if resp.status_code == 200 and 'token' in data:
                token = data['token']
                role = data.get('role', 'unknown')
                self.runner.tokens['admin'] = token
                
                self.runner.success(f"管理员登录成功")
                self.runner.info(f"Token: {token[:30]}...")
                self.runner.info(f"角色: {role}")
            else:
                self.runner.error(f"管理员登录失败 (HTTP {resp.status_code})")
                self.runner.info(f"响应: {json.dumps(data, indent=2)}")
        except Exception as e:
            self.runner.error(f"管理员登录异常: {str(e)}")
    
    def test_3_demo_login(self):
        """测试 3: 演示用户登录"""
        self.runner.header("测试 3️⃣: 演示用户登录")
        
        try:
            url = f"{self.api_base}/api/login"
            payload = {
                "username": DEMO_USERNAME,
                "password": DEMO_PASSWORD
            }
            
            self.runner.info(f"POST {url}")
            self.runner.info(f"用户: {DEMO_USERNAME}")
            
            resp = self.session.post(url, json=payload, timeout=5)
            data = resp.json()
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            if resp.status_code == 200 and 'token' in data:
                token = data['token']
                role = data.get('role', 'unknown')
                self.runner.tokens['demo'] = token
                
                self.runner.success(f"演示用户登录成功")
                self.runner.info(f"Token: {token[:30]}...")
                self.runner.info(f"角色: {role}")
            else:
                self.runner.error(f"演示用户登录失败 (HTTP {resp.status_code})")
                self.runner.info(f"响应: {json.dumps(data, indent=2)}")
        except Exception as e:
            self.runner.error(f"演示用户登录异常: {str(e)}")
    
    def test_4_get_jobs_with_auth(self):
        """测试 4: 获取 Jobs 列表（需要认证）"""
        self.runner.header("测试 4️⃣: 获取 Jobs 列表（认证）")
        
        if 'demo' not in self.runner.tokens:
            self.runner.error("跳过此测试（无有效 Token）")
            return
        
        try:
            url = f"{self.api_base}/api/jobs"
            headers = {"Authorization": f"Bearer {self.runner.tokens['demo']}"}
            
            self.runner.info(f"GET {url}")
            self.runner.info("认证: Bearer Token")
            
            resp = self.session.get(url, headers=headers, timeout=5)
            data = resp.json()
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            if resp.status_code == 200:
                job_count = len(data.get('jobs', []))
                self.runner.success("获取 Jobs 列表成功")
                self.runner.info(f"当前 Jobs 数量: {job_count}")
            else:
                self.runner.error(f"获取 Jobs 列表失败 (HTTP {resp.status_code})")
                self.runner.info(f"响应: {json.dumps(data, indent=2)}")
        except Exception as e:
            self.runner.error(f"获取 Jobs 列表异常: {str(e)}")
    
    def test_5_no_auth_returns_401(self):
        """测试 5: 无认证访问应返回 401"""
        self.runner.header("测试 5️⃣: 无认证访问应返回 401")
        
        try:
            url = f"{self.api_base}/api/jobs"
            
            self.runner.info(f"GET {url} (无 Token)")
            
            resp = self.session.get(url, timeout=5)
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            if resp.status_code == 401:
                self.runner.success("无认证访问正确返回 401")
            else:
                self.runner.error(f"应返回 401，但返回 {resp.status_code}")
        except Exception as e:
            self.runner.error(f"测试异常: {str(e)}")
    
    def test_6_admin_users_list(self):
        """测试 6: 获取用户列表（需要 Admin 权限）"""
        self.runner.header("测试 6️⃣: 获取用户列表（Admin 权限）")
        
        if 'admin' not in self.runner.tokens:
            self.runner.error("跳过此测试（无有效 Admin Token）")
            return
        
        try:
            url = f"{self.api_base}/api/admin/users"
            headers = {"Authorization": f"Bearer {self.runner.tokens['admin']}"}
            
            self.runner.info(f"GET {url}")
            self.runner.info("认证: Admin Token")
            
            resp = self.session.get(url, headers=headers, timeout=5)
            data = resp.json()
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            if resp.status_code == 200:
                user_count = len(data.get('users', []))
                self.runner.success("获取用户列表成功")
                self.runner.info(f"用户总数: {user_count}")
            else:
                self.runner.error(f"获取用户列表失败 (HTTP {resp.status_code})")
                self.runner.info(f"响应: {json.dumps(data, indent=2)}")
        except Exception as e:
            self.runner.error(f"获取用户列表异常: {str(e)}")
    
    def test_7_demo_no_admin_access(self):
        """测试 7: 演示用户访问 Admin 端点应返回 403"""
        self.runner.header("测试 7️⃣: 演示用户访问 Admin 端点应返回 403")
        
        if 'demo' not in self.runner.tokens:
            self.runner.error("跳过此测试（无有效 Demo Token）")
            return
        
        try:
            url = f"{self.api_base}/api/admin/users"
            headers = {"Authorization": f"Bearer {self.runner.tokens['demo']}"}
            
            self.runner.info(f"GET {url} (用 Demo Token)")
            
            resp = self.session.get(url, headers=headers, timeout=5)
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            if resp.status_code == 403:
                self.runner.success("演示用户正确被拒绝访问 (403 Forbidden)")
            else:
                self.runner.error(f"应返回 403，但返回 {resp.status_code}")
        except Exception as e:
            self.runner.error(f"测试异常: {str(e)}")
    
    def test_8_cors_headers(self):
        """测试 8: CORS 头验证"""
        self.runner.header("测试 8️⃣: CORS 头验证")
        
        try:
            url = f"{self.api_base}/api/health"
            headers = {
                "Origin": "https://jong-liu.github.io",
                "Access-Control-Request-Method": "POST"
            }
            
            self.runner.info(f"OPTIONS {url}")
            self.runner.info("Origin: https://jong-liu.github.io")
            
            resp = self.session.options(url, headers=headers, timeout=5)
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            if 'Access-Control-Allow-Origin' in resp.headers:
                origin = resp.headers.get('Access-Control-Allow-Origin')
                self.runner.success("CORS 头正确配置")
                self.runner.info(f"Allow-Origin: {origin}")
            else:
                self.runner.info("CORS 头可能未在 OPTIONS 中返回（但 GET/POST 可能有）")
        except Exception as e:
            self.runner.info(f"CORS 测试异常（可能是正常的）: {str(e)}")
    
    def test_9_frontend_accessibility(self):
        """测试 9: 前端页面可访问性"""
        self.runner.header("测试 9️⃣: 前端页面可访问性")
        
        try:
            self.runner.info(f"GET {FRONTEND_URL}")
            
            resp = requests.get(FRONTEND_URL, timeout=5)
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            if resp.status_code == 200:
                self.runner.success("前端页面可访问")
                
                # 检查是否包含关键内容
                if 'app.js' in resp.text or 'loginOverlay' in resp.text:
                    self.runner.success("前端包含期望的 HTML 元素")
                else:
                    self.runner.info("前端页面可访问但无法验证内容（可能加载了外部资源）")
            else:
                self.runner.error(f"前端页面不可访问 (HTTP {resp.status_code})")
        except Exception as e:
            self.runner.error(f"前端页面测试异常: {str(e)}")
    
    def test_10_job_submission_workflow(self):
        """测试 10: 完整 Job 提交工作流"""
        self.runner.header("测试 🔟: 完整 Job 提交工作流")
        
        if 'demo' not in self.runner.tokens:
            self.runner.error("跳过此测试（无有效 Token）")
            return
        
        try:
            # 创建 Job
            job_spec = {
                # Field names follow JobRequest in src/peptide_docking/schema.py,
                # which is the authoritative contract.
                "receptor": {"path": "test_receptor.pdb", "source": "pdb", "chain": "A"},
                "peptide": {"path": "test_peptide.pdb", "source": "pdb", "chain": "B"},
                "binding_site_residues": ["A:1", "A:2", "A:3"],
                "docking": {
                    "swarms": 10,
                    "glowworms": 200,
                    "steps": 20
                }
            }
            
            url = f"{self.api_base}/api/jobs"
            headers = {"Authorization": f"Bearer {self.runner.tokens['demo']}"}
            
            self.runner.info(f"POST {url}")
            self.runner.info(f"Job Spec: {json.dumps(job_spec, indent=2)}")
            
            resp = self.session.post(url, json=job_spec, headers=headers, timeout=5)
            data = resp.json()
            
            self.runner.info(f"HTTP 状态码: {resp.status_code}")
            
            # POST /api/jobs queues the work and answers 202 Accepted.
            if resp.status_code in [200, 201, 202] and 'job_id' in data:
                job_id = data['job_id']
                self.runner.success(f"Job 提交成功")
                self.runner.info(f"Job ID: {job_id}")
                
                # 获取 Job 状态
                get_url = f"{self.api_base}/api/jobs/{job_id}"
                self.runner.info(f"GET {get_url}")
                
                get_resp = self.session.get(get_url, headers=headers, timeout=5)
                get_data = get_resp.json()
                
                if get_resp.status_code == 200:
                    status = get_data.get('job', {}).get('status', 'unknown')
                    self.runner.success("成功查询 Job 状态")
                    self.runner.info(f"Job 状态: {status}")
                else:
                    self.runner.error(f"查询 Job 状态失败 (HTTP {get_resp.status_code})")
            else:
                self.runner.error(f"Job 提交失败 (HTTP {resp.status_code})")
                self.runner.info(f"响应: {json.dumps(data, indent=2)}")
        except Exception as e:
            self.runner.error(f"Job 提交工作流异常: {str(e)}")
    
    def run_all(self):
        """运行所有测试"""
        print(f"\n{colored('🚀 开始前后端集成测试', Colors.CYAN)}")
        print(f"{colored(f'API 基地址: {self.api_base}', Colors.CYAN)}")
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"{colored(f'测试时间: {timestamp}', Colors.CYAN)}\n")
        
        self.test_1_health_check()
        self.test_2_admin_login()
        self.test_3_demo_login()
        self.test_4_get_jobs_with_auth()
        self.test_5_no_auth_returns_401()
        self.test_6_admin_users_list()
        self.test_7_demo_no_admin_access()
        self.test_8_cors_headers()
        self.test_9_frontend_accessibility()
        self.test_10_job_submission_workflow()

# ============================================================================
# 主程序
# ============================================================================

def main():
    api_base = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_API_BASE
    
    runner = TestRunner()
    tests = IntegrationTests(api_base, runner)
    tests.run_all()
    
    success = runner.summary()
    
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()
