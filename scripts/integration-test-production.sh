#!/bin/bash
# ============================================================================
# 前后端集成测试套件
# Protein-Peptide Docking Platform
# 
# 目的：验证前端（GitHub Pages）→ 后端（140.114.98.97）的完整连接
# 
# 使用：
#   bash scripts/integration-test-production.sh https://140.114.98.97:5000
# ============================================================================

set -e

# 配置
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_BASE="${1:-${API_BASE:-https://140.114.98.97/docking}}"
ADMIN_USER="admin"
DEMO_USER="demo"
TEST_RESULTS=()
PASSED=0
FAILED=0

# 颜色输出
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# ============================================================================
# 辅助函数
# ============================================================================

print_header() {
    echo -e "\n${BLUE}════════════════════════════════════════════════════════${NC}"
    echo -e "${BLUE}$1${NC}"
    echo -e "${BLUE}════════════════════════════════════════════════════════${NC}\n"
}

test_pass() {
    echo -e "${GREEN}✅ PASS${NC}: $1"
    ((PASSED++))
    TEST_RESULTS+=("PASS: $1")
}

test_fail() {
    echo -e "${RED}❌ FAIL${NC}: $1"
    ((FAILED++))
    TEST_RESULTS+=("FAIL: $1")
}

test_info() {
    echo -e "${YELLOW}ℹ️  INFO${NC}: $1"
}

# ============================================================================
# 测试 1: 健康检查
# ============================================================================

print_header "测试 1️⃣: 健康检查"

echo "目标: GET /api/health"
echo "API: $API_BASE/api/health"

RESPONSE=$(curl -s -k -w "\n%{http_code}" "$API_BASE/api/health")
HTTP_CODE=$(echo "$RESPONSE" | tail -n1)
BODY=$(echo "$RESPONSE" | head -n-1)

echo "响应: $BODY"
echo "HTTP 状态码: $HTTP_CODE"

if [ "$HTTP_CODE" -eq 200 ]; then
    if echo "$BODY" | grep -q "ok"; then
        test_pass "健康检查成功"
    else
        test_fail "健康检查返回格式不正确"
    fi
else
    test_fail "健康检查失败 (HTTP $HTTP_CODE)"
fi

# ============================================================================
# 测试 2: 登录（管理员账户）
# ============================================================================

print_header "测试 2️⃣: 管理员登录"

echo "目标: POST /api/login"
echo "用户: $ADMIN_USER"

# 从 .env 读取密码。不内置预设值：本文件已提交到公开 repo，
# 任何写死的密码都等同于公开。
ADMIN_PASS="${ADMIN_PASSWORD:-$(grep -m1 '^ADMIN_PASSWORD=' "$REPO_ROOT/backend/.env" 2>/dev/null | cut -d= -f2-)}"
if [ -z "$ADMIN_PASS" ]; then
    echo "FATAL: 找不到 ADMIN_PASSWORD（请设定环境变数或填好 backend/.env）" >&2
    exit 1
fi

LOGIN_RESPONSE=$(curl -s -k -w "\n%{http_code}" -X POST "$API_BASE/api/login" \
    -H "Content-Type: application/json" \
    -d "{\"username\":\"$ADMIN_USER\",\"password\":\"$ADMIN_PASS\"}")

LOGIN_HTTP_CODE=$(echo "$LOGIN_RESPONSE" | tail -n1)
LOGIN_BODY=$(echo "$LOGIN_RESPONSE" | head -n-1)

echo "响应: $LOGIN_BODY"
echo "HTTP 状态码: $LOGIN_HTTP_CODE"

if [ "$LOGIN_HTTP_CODE" -eq 200 ]; then
    # 提取 token
    ADMIN_TOKEN=$(echo "$LOGIN_BODY" | grep -o '"token":"[^"]*' | cut -d'"' -f4)
    
    if [ -n "$ADMIN_TOKEN" ]; then
        test_pass "管理员登录成功，Token: ${ADMIN_TOKEN:0:20}..."
        ADMIN_ROLE=$(echo "$LOGIN_BODY" | grep -o '"role":"[^"]*' | cut -d'"' -f4)
        test_info "角色: $ADMIN_ROLE"
    else
        test_fail "登录返回但无法解析 Token"
    fi
else
    test_fail "管理员登录失败 (HTTP $LOGIN_HTTP_CODE)"
    ADMIN_TOKEN=""
fi

# ============================================================================
# 测试 3: 演示用户登录
# ============================================================================

print_header "测试 3️⃣: 演示用户登录"

echo "目标: POST /api/login"
echo "用户: $DEMO_USER"

DEMO_PASS="${DEMO_PASSWORD:-$(grep -m1 '^DEMO_PASSWORD=' "$REPO_ROOT/backend/.env" 2>/dev/null | cut -d= -f2-)}"
if [ -z "$DEMO_PASS" ]; then
    echo "FATAL: 找不到 DEMO_PASSWORD（请设定环境变数或填好 backend/.env）" >&2
    exit 1
fi

DEMO_LOGIN_RESPONSE=$(curl -s -k -w "\n%{http_code}" -X POST "$API_BASE/api/login" \
    -H "Content-Type: application/json" \
    -d "{\"username\":\"$DEMO_USER\",\"password\":\"$DEMO_PASS\"}")

DEMO_LOGIN_HTTP_CODE=$(echo "$DEMO_LOGIN_RESPONSE" | tail -n1)
DEMO_LOGIN_BODY=$(echo "$DEMO_LOGIN_RESPONSE" | head -n-1)

echo "响应: $DEMO_LOGIN_BODY"
echo "HTTP 状态码: $DEMO_LOGIN_HTTP_CODE"

if [ "$DEMO_LOGIN_HTTP_CODE" -eq 200 ]; then
    DEMO_TOKEN=$(echo "$DEMO_LOGIN_BODY" | grep -o '"token":"[^"]*' | cut -d'"' -f4)
    
    if [ -n "$DEMO_TOKEN" ]; then
        test_pass "演示用户登录成功，Token: ${DEMO_TOKEN:0:20}..."
        DEMO_ROLE=$(echo "$DEMO_LOGIN_BODY" | grep -o '"role":"[^"]*' | cut -d'"' -f4)
        test_info "角色: $DEMO_ROLE"
    else
        test_fail "登录返回但无法解析 Token"
    fi
else
    test_fail "演示用户登录失败 (HTTP $DEMO_LOGIN_HTTP_CODE)"
    DEMO_TOKEN=""
fi

# ============================================================================
# 测试 4: 获取 Jobs 列表（需要认证）
# ============================================================================

print_header "测试 4️⃣: 获取 Jobs 列表（认证）"

if [ -z "$DEMO_TOKEN" ]; then
    test_fail "跳过此测试（无有效 Token）"
else
    echo "目标: GET /api/jobs"
    echo "认证: Bearer Token"
    
    JOBS_RESPONSE=$(curl -s -k -w "\n%{http_code}" "$API_BASE/api/jobs" \
        -H "Authorization: Bearer $DEMO_TOKEN")
    
    JOBS_HTTP_CODE=$(echo "$JOBS_RESPONSE" | tail -n1)
    JOBS_BODY=$(echo "$JOBS_RESPONSE" | head -n-1)
    
    echo "响应: $JOBS_BODY"
    echo "HTTP 状态码: $JOBS_HTTP_CODE"
    
    if [ "$JOBS_HTTP_CODE" -eq 200 ]; then
        test_pass "获取 Jobs 列表成功"
        # 统计 job 数量
        JOB_COUNT=$(echo "$JOBS_BODY" | grep -o '"job_id"' | wc -l)
        test_info "当前 Jobs 数量: $JOB_COUNT"
    else
        test_fail "获取 Jobs 列表失败 (HTTP $JOBS_HTTP_CODE)"
    fi
fi

# ============================================================================
# 测试 5: 无认证访问应返回 401
# ============================================================================

print_header "测试 5️⃣: 无认证访问应返回 401"

echo "目标: GET /api/jobs (无 Token)"

NO_AUTH_RESPONSE=$(curl -s -k -w "\n%{http_code}" "$API_BASE/api/jobs")

NO_AUTH_HTTP_CODE=$(echo "$NO_AUTH_RESPONSE" | tail -n1)

echo "HTTP 状态码: $NO_AUTH_HTTP_CODE"

if [ "$NO_AUTH_HTTP_CODE" -eq 401 ]; then
    test_pass "无认证访问正确返回 401"
else
    test_fail "无认证访问应返回 401，但返回 $NO_AUTH_HTTP_CODE"
fi

# ============================================================================
# 测试 6: 获取管理员用户列表（需要 admin 权限）
# ============================================================================

print_header "测试 6️⃣: 获取用户列表（Admin 权限）"

if [ -z "$ADMIN_TOKEN" ]; then
    test_fail "跳过此测试（无有效 Admin Token）"
else
    echo "目标: GET /api/admin/users"
    echo "认证: Admin Token"
    
    ADMIN_USERS_RESPONSE=$(curl -s -k -w "\n%{http_code}" "$API_BASE/api/admin/users" \
        -H "Authorization: Bearer $ADMIN_TOKEN")
    
    ADMIN_USERS_HTTP_CODE=$(echo "$ADMIN_USERS_RESPONSE" | tail -n1)
    ADMIN_USERS_BODY=$(echo "$ADMIN_USERS_RESPONSE" | head -n-1)
    
    echo "响应: $ADMIN_USERS_BODY"
    echo "HTTP 状态码: $ADMIN_USERS_HTTP_CODE"
    
    if [ "$ADMIN_USERS_HTTP_CODE" -eq 200 ]; then
        test_pass "获取用户列表成功"
        USER_COUNT=$(echo "$ADMIN_USERS_BODY" | grep -o '"username"' | wc -l)
        test_info "用户总数: $USER_COUNT"
    else
        test_fail "获取用户列表失败 (HTTP $ADMIN_USERS_HTTP_CODE)"
    fi
fi

# ============================================================================
# 测试 7: 演示用户访问 Admin 端点应返回 403
# ============================================================================

print_header "测试 7️⃣: 演示用户访问 Admin 端点应返回 403"

if [ -z "$DEMO_TOKEN" ]; then
    test_fail "跳过此测试（无有效 Demo Token）"
else
    echo "目标: GET /api/admin/users (用 Demo Token)"
    
    DEMO_ADMIN_RESPONSE=$(curl -s -k -w "\n%{http_code}" "$API_BASE/api/admin/users" \
        -H "Authorization: Bearer $DEMO_TOKEN")
    
    DEMO_ADMIN_HTTP_CODE=$(echo "$DEMO_ADMIN_RESPONSE" | tail -n1)
    
    echo "HTTP 状态码: $DEMO_ADMIN_HTTP_CODE"
    
    if [ "$DEMO_ADMIN_HTTP_CODE" -eq 403 ]; then
        test_pass "演示用户正确被拒绝访问 (403 Forbidden)"
    else
        test_fail "演示用户不应访问 Admin 端点，应返回 403，但返回 $DEMO_ADMIN_HTTP_CODE"
    fi
fi

# ============================================================================
# 测试 8: CORS 头验证
# ============================================================================

print_header "测试 8️⃣: CORS 头验证"

echo "目标: 验证 CORS 头配置"
echo "来源: https://jong-liu.github.io"

CORS_RESPONSE=$(curl -s -k -i -X OPTIONS "$API_BASE/api/health" \
    -H "Origin: https://jong-liu.github.io" \
    -H "Access-Control-Request-Method: POST" 2>&1 | grep -i "access-control")

echo "CORS 头:"
echo "$CORS_RESPONSE"

if echo "$CORS_RESPONSE" | grep -q "Access-Control-Allow-Origin"; then
    test_pass "CORS 头正确配置"
else
    test_fail "CORS 头未正确配置"
fi

# ============================================================================
# 测试 9: SSL/TLS 证书信息（可选）
# ============================================================================

print_header "测试 9️⃣: SSL/TLS 证书信息"

if [[ "$API_BASE" == https://* ]]; then
    echo "目标: 验证 HTTPS 连接"
    
    CERT_INFO=$(echo | openssl s_client -servername "${API_BASE#https://}" -connect "${API_BASE#https://}" 2>/dev/null | openssl x509 -noout -text 2>/dev/null | grep -A 5 "Subject:\|Not Before:\|Not After:" || echo "无法获取证书信息")
    
    if echo "$CERT_INFO" | grep -q "Subject:"; then
        test_pass "HTTPS 连接成功，证书有效"
        echo "$CERT_INFO"
    else
        test_info "HTTPS 连接可用（可能是自签名证书）"
    fi
else
    test_info "跳过 SSL 检查（非 HTTPS 连接）"
fi

# ============================================================================
# 测试 10: 前端 GitHub Pages 连接性（可选）
# ============================================================================

print_header "测试 🔟: 前端页面可访问性"

FRONTEND_URL="https://jong-liu.github.io/protein-peptide-docking-task"

echo "目标: 验证前端页面是否可访问"
echo "URL: $FRONTEND_URL"

FRONTEND_RESPONSE=$(curl -s -w "\n%{http_code}" "$FRONTEND_URL")
FRONTEND_HTTP_CODE=$(echo "$FRONTEND_RESPONSE" | tail -n1)

echo "HTTP 状态码: $FRONTEND_HTTP_CODE"

if [ "$FRONTEND_HTTP_CODE" -eq 200 ]; then
    test_pass "前端页面可访问"
    
    # 检查是否包含 app.js
    if echo "$FRONTEND_RESPONSE" | head -n-1 | grep -q "app.js"; then
        test_pass "前端包含 app.js"
    else
        test_info "app.js 未在 HTML 中直接引用（可能通过其他方式加载）"
    fi
else
    test_fail "前端页面不可访问 (HTTP $FRONTEND_HTTP_CODE)"
fi

# ============================================================================
# 测试 11: 完整工作流测试（可选）
# ============================================================================

print_header "测试 1️⃣1️⃣: 完整工作流（提交 Job）"

if [ -z "$DEMO_TOKEN" ]; then
    test_fail "跳过此测试（无有效 Token）"
else
    echo "目标: 创建新的 Docking Job"
    
    # 创建一个测试 Job Spec
    JOB_SPEC='{
        "receptor": {"filename": "test_receptor.pdb", "type": "pdb"},
        "peptide": {"filename": "test_peptide.pdb", "type": "pdb"},
        "binding_site": "A:1-50",
        "docking_params": {"method": "lightdock", "swarms": 10, "glowworms": 200}
    }'
    
    echo "Job Spec: $JOB_SPEC"
    
    SUBMIT_RESPONSE=$(curl -s -k -w "\n%{http_code}" -X POST "$API_BASE/api/jobs" \
        -H "Content-Type: application/json" \
        -H "Authorization: Bearer $DEMO_TOKEN" \
        -d "$JOB_SPEC")
    
    SUBMIT_HTTP_CODE=$(echo "$SUBMIT_RESPONSE" | tail -n1)
    SUBMIT_BODY=$(echo "$SUBMIT_RESPONSE" | head -n-1)
    
    echo "响应: $SUBMIT_BODY"
    echo "HTTP 状态码: $SUBMIT_HTTP_CODE"
    
    if [ "$SUBMIT_HTTP_CODE" -eq 200 ] || [ "$SUBMIT_HTTP_CODE" -eq 201 ]; then
        JOB_ID=$(echo "$SUBMIT_BODY" | grep -o '"job_id":"[^"]*' | cut -d'"' -f4)
        
        if [ -n "$JOB_ID" ]; then
            test_pass "Job 提交成功，Job ID: $JOB_ID"
            
            # 尝试获取这个 Job 的状态
            sleep 1
            GET_JOB_RESPONSE=$(curl -s -k -w "\n%{http_code}" "$API_BASE/api/jobs/$JOB_ID" \
                -H "Authorization: Bearer $DEMO_TOKEN")
            
            GET_JOB_HTTP_CODE=$(echo "$GET_JOB_RESPONSE" | tail -n1)
            GET_JOB_BODY=$(echo "$GET_JOB_RESPONSE" | head -n-1)
            
            echo "Job 状态响应: $GET_JOB_BODY"
            
            if [ "$GET_JOB_HTTP_CODE" -eq 200 ]; then
                test_pass "成功查询 Job 状态"
                JOB_STATUS=$(echo "$GET_JOB_BODY" | grep -o '"status":"[^"]*' | cut -d'"' -f4)
                test_info "Job 状态: $JOB_STATUS"
            else
                test_fail "查询 Job 状态失败 (HTTP $GET_JOB_HTTP_CODE)"
            fi
        else
            test_fail "提交成功但无法解析 Job ID"
        fi
    else
        test_fail "Job 提交失败 (HTTP $SUBMIT_HTTP_CODE)"
    fi
fi

# ============================================================================
# 测试摘要
# ============================================================================

print_header "📊 测试摘要"

echo -e "总测试数: $((PASSED + FAILED))"
echo -e "${GREEN}通过: $PASSED${NC}"
echo -e "${RED}失败: $FAILED${NC}"

echo -e "\n${BLUE}详细结果:${NC}"
for result in "${TEST_RESULTS[@]}"; do
    if [[ $result == PASS* ]]; then
        echo -e "${GREEN}✅ $result${NC}"
    else
        echo -e "${RED}❌ $result${NC}"
    fi
done

# ============================================================================
# 最终判定
# ============================================================================

echo ""
if [ "$FAILED" -eq 0 ]; then
    echo -e "${GREEN}════════════════════════════════════════════════════════${NC}"
    echo -e "${GREEN}✅ 所有测试通过！前后端连接正常${NC}"
    echo -e "${GREEN}════════════════════════════════════════════════════════${NC}"
    exit 0
else
    echo -e "${RED}════════════════════════════════════════════════════════${NC}"
    echo -e "${RED}❌ 有 $FAILED 个测试失败，请检查错误日志${NC}"
    echo -e "${RED}════════════════════════════════════════════════════════${NC}"
    exit 1
fi
