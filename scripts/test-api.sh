#!/bin/bash
# Manual API Integration Tests — Using curl
#
# Tests complete workflows without pytest
# Usage: bash scripts/test-api.sh [api_url] [admin_pass]
#
# Examples:
#   bash scripts/test-api.sh http://localhost:5000 admin
#   bash scripts/test-api.sh https://api.example.com secret

set -e

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Configuration
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

API_URL="${1:-http://localhost:5000}"
ADMIN_PASS="${2:-admin}"
TEMP_DIR="/tmp/docking-test-$$"

# Color output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# Counters
TESTS_PASSED=0
TESTS_FAILED=0

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Helper Functions
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log() {
  echo -e "${BLUE}[*]${NC} $*"
}

pass() {
  echo -e "${GREEN}[✓]${NC} $*"
  ((TESTS_PASSED++))
}

fail() {
  echo -e "${RED}[✗]${NC} $*"
  ((TESTS_FAILED++))
}

warn() {
  echo -e "${YELLOW}[!]${NC} $*"
}

test_endpoint() {
  local name="$1"
  local method="$2"
  local path="$3"
  local data="$4"
  local expected_status="$5"
  local token="$6"
  
  log "Testing: $name"
  
  # Build curl command
  local curl_cmd="curl -s -X $method $API_URL$path"
  
  if [ -n "$token" ]; then
    curl_cmd="$curl_cmd -H \"Authorization: Bearer $token\""
  fi
  
  curl_cmd="$curl_cmd -H \"Content-Type: application/json\""
  
  if [ -n "$data" ]; then
    curl_cmd="$curl_cmd -d '$data'"
  fi
  
  curl_cmd="$curl_cmd -w \"\n%{http_code}\""
  
  # Execute
  local response=$(eval "$curl_cmd")
  local status=$(echo "$response" | tail -1)
  local body=$(echo "$response" | sed '$d')
  
  # Check status
  if [ "$status" = "$expected_status" ]; then
    pass "$name (HTTP $status)"
    echo "$body" > "$TEMP_DIR/last_response.json"
  else
    fail "$name (expected $expected_status, got $status)"
    echo "$body"
  fi
}

extract_json_field() {
  local json="$1"
  local field="$2"
  
  echo "$json" | grep -o "\"$field\":\"[^\"]*\"" | cut -d'"' -f4
}

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Setup
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

mkdir -p "$TEMP_DIR"
trap "rm -rf $TEMP_DIR" EXIT

echo
echo "════════════════════════════════════════════════════════════════"
echo "🧬 API Integration Tests"
echo "════════════════════════════════════════════════════════════════"
echo "API URL: $API_URL"
echo "Temp Dir: $TEMP_DIR"
echo

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Test 1: Health Check
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

echo -e "${YELLOW}📋 Suite 1: Health & Public Endpoints${NC}"

test_endpoint \
  "Health check" \
  "GET" \
  "/api/health" \
  "" \
  "200"

echo

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Test 2: Authentication
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

echo -e "${YELLOW}📋 Suite 2: Authentication${NC}"

test_endpoint \
  "Admin login" \
  "POST" \
  "/api/login" \
  '{"username": "admin", "password": "'$ADMIN_PASS'"}' \
  "200"

ADMIN_TOKEN=$(cat "$TEMP_DIR/last_response.json" | grep -o '"token":"[^"]*"' | cut -d'"' -f4)
pass "Extracted admin token: ${ADMIN_TOKEN:0:20}..."

test_endpoint \
  "Invalid credentials" \
  "POST" \
  "/api/login" \
  '{"username": "admin", "password": "wrong"}' \
  "401"

test_endpoint \
  "Register user" \
  "POST" \
  "/api/register" \
  '{"username": "testuser", "email": "test@example.com", "password": "password123"}' \
  "201"

echo

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Test 3: User Approval & Login
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

echo -e "${YELLOW}📋 Suite 3: User Approval & Login${NC}"

test_endpoint \
  "Approve user" \
  "POST" \
  "/api/admin/users/testuser/approve" \
  "" \
  "200" \
  "$ADMIN_TOKEN"

test_endpoint \
  "Login as regular user" \
  "POST" \
  "/api/login" \
  '{"username": "testuser", "password": "password123"}' \
  "200"

USER_TOKEN=$(cat "$TEMP_DIR/last_response.json" | grep -o '"token":"[^"]*"' | cut -d'"' -f4)
pass "Extracted user token: ${USER_TOKEN:0:20}..."

echo

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Test 4: Job Submission
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

echo -e "${YELLOW}📋 Suite 4: Job Submission${NC}"

JOB_SPEC='{
  "receptor": {
    "source": "sequence",
    "sequence": "MVHLTPEEKS",
    "chain": "A"
  },
  "peptide": {
    "source": "sequence",
    "sequence": "RPKLGYAA",
    "chain": "B"
  },
  "docking": {
    "swarms": 10,
    "glowworms": 5,
    "steps": 100
  },
  "output": {
    "top_complexes": 9
  }
}'

test_endpoint \
  "Submit job" \
  "POST" \
  "/api/jobs" \
  "$JOB_SPEC" \
  "202" \
  "$USER_TOKEN"

JOB_ID=$(cat "$TEMP_DIR/last_response.json" | grep -o '"job_id":"[^"]*"' | cut -d'"' -f4)
pass "Extracted job ID: $JOB_ID"

echo

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Test 5: Job Status & History
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

echo -e "${YELLOW}📋 Suite 5: Job Status & History${NC}"

test_endpoint \
  "Get job details" \
  "GET" \
  "/api/jobs/$JOB_ID" \
  "" \
  "200" \
  "$USER_TOKEN"

test_endpoint \
  "List user jobs" \
  "GET" \
  "/api/jobs" \
  "" \
  "200" \
  "$USER_TOKEN"

echo

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Test 6: Access Control
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

echo -e "${YELLOW}📋 Suite 6: Access Control${NC}"

# Test unauthorized access
test_endpoint \
  "Submit job without token" \
  "POST" \
  "/api/jobs" \
  "$JOB_SPEC" \
  "401"

# Test non-admin access to admin endpoint
test_endpoint \
  "List users (non-admin)" \
  "GET" \
  "/api/admin/users" \
  "" \
  "403" \
  "$USER_TOKEN"

echo

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Test 7: Admin Operations
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

echo -e "${YELLOW}📋 Suite 7: Admin Operations${NC}"

test_endpoint \
  "List all users" \
  "GET" \
  "/api/admin/users" \
  "" \
  "200" \
  "$ADMIN_TOKEN"

echo

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Results
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

echo "════════════════════════════════════════════════════════════════"
echo "📊 Test Results"
echo "════════════════════════════════════════════════════════════════"
echo -e "${GREEN}✓ Passed: $TESTS_PASSED${NC}"
echo -e "${RED}✗ Failed: $TESTS_FAILED${NC}"
echo "════════════════════════════════════════════════════════════════"
echo

if [ $TESTS_FAILED -eq 0 ]; then
  echo -e "${GREEN}✅ All tests passed!${NC}"
  exit 0
else
  echo -e "${RED}❌ Some tests failed!${NC}"
  exit 1
fi
