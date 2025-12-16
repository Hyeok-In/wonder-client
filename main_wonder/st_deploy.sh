#!/bin/bash
################################################################################
# 여러 서버에 st_wonder.py 파일을 서버별 맞춤 설정으로 배포하는 스크립트
################################################################################

# 배포 설정
SOURCE_FILE="/home/hdc/new_wonder/st_wonder.py"
USERNAME="hdc"
PASSWORD="1234"
TARGET_DIR="/home/hdc/new_wonder"
TARGET_FILE="st_wonder.py"

# 대상 서버 목록 및 포트 매핑
# 각 서버의 IP와 포트가 매칭 (11.0.0.2 → 11.0.0.2:10002)
declare -A SERVER_PORTS=(
    ["11.0.0.2"]="10002"
    ["11.0.0.3"]="10003"
    ["11.0.0.4"]="10004"
    ["11.0.0.5"]="10005"
    ["11.0.0.6"]="10006"
    ["11.0.0.7"]="10007"
)

SERVERS=(
    "11.0.0.2"
    "11.0.0.3"
    "11.0.0.4"
    "11.0.0.5"
    "11.0.0.6"
    "11.0.0.7"
)

# 색상 코드
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 결과 추적
SUCCESS_COUNT=0
FAIL_COUNT=0
declare -A RESULTS

# 임시 디렉토리
TEMP_DIR="/tmp/deploy_temp_$$"

################################################################################
# sshpass 설치 확인
################################################################################
if ! command -v sshpass &> /dev/null; then
    echo -e "${RED}❌ sshpass가 설치되어 있지 않습니다.${NC}"
    echo "다음 명령어로 설치하세요:"
    echo "  Ubuntu/Debian: sudo apt-get install sshpass"
    echo "  CentOS/RHEL: sudo yum install sshpass"
    echo "  macOS: brew install hudochenkov/sshpass/sshpass"
    exit 1
fi

################################################################################
# 원본 파일 확인
################################################################################
if [ ! -f "$SOURCE_FILE" ]; then
    echo -e "${RED}❌ 원본 파일을 찾을 수 없습니다: $SOURCE_FILE${NC}"
    exit 1
fi

################################################################################
# 임시 디렉토리 생성
################################################################################
mkdir -p "$TEMP_DIR"

# 스크립트 종료 시 임시 디렉토리 삭제
trap "rm -rf $TEMP_DIR" EXIT

################################################################################
# 배포 시작
################################################################################
echo "============================================================"
echo "배포 시작"
echo "============================================================"
echo "원본 파일: $SOURCE_FILE"
echo "대상 서버: ${#SERVERS[@]}개"
echo "대상 경로: $TARGET_DIR/$TARGET_FILE"
echo ""

################################################################################
# 각 서버에 맞춤 배포
################################################################################
for SERVER in "${SERVERS[@]}"; do
    PORT="${SERVER_PORTS[$SERVER]}"
    
    echo ""
    echo "============================================================"
    echo -e "${BLUE}[배포] $SERVER → $TARGET_DIR/$TARGET_FILE${NC}"
    echo -e "${YELLOW}[설정] callback_url: http://$SERVER:$PORT/v1/callback${NC}"
    echo "============================================================"
    
    # 1) 서버별 맞춤 파일 생성
    TEMP_FILE="$TEMP_DIR/${TARGET_FILE}_${SERVER}"
    
    echo "[1/3] 서버별 맞춤 파일 생성 중..."
    
    # callback_url 패턴을 찾아서 해당 서버의 IP와 포트로 변경 (모든 발생 위치)
    sed "s|\"callback_url\": \"http://11\.0\.0\.[0-9]\+:[0-9]\+/v1/callback\"|\"callback_url\": \"http://${SERVER}:${PORT}/v1/callback\"|g" \
        "$SOURCE_FILE" > "$TEMP_FILE"
    
    if [ $? -ne 0 ]; then
        echo -e "${RED}❌ 파일 수정 실패: $SERVER${NC}"
        RESULTS[$SERVER]="failed"
        ((FAIL_COUNT++))
        continue
    fi
    
    # 변경 내용 확인 출력 (모든 callback_url 라인 표시)
    CALLBACK_LINES=$(grep -n "callback_url" "$TEMP_FILE")
    if [ -n "$CALLBACK_LINES" ]; then
        echo -e "  ${GREEN}변경된 줄:${NC}"
        while IFS= read -r line; do
            echo -e "  ${GREEN}→ $line${NC}"
        done <<< "$CALLBACK_LINES"
    fi
    
    # 2) 대상 서버에 디렉토리 생성
    echo "[2/3] 디렉토리 생성: $TARGET_DIR"
    sshpass -p "$PASSWORD" ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 \
        "${USERNAME}@${SERVER}" "mkdir -p ${TARGET_DIR}" 2>/dev/null
    
    if [ $? -ne 0 ]; then
        echo -e "${YELLOW}[경고] 디렉토리 생성 실패 (이미 존재할 수 있음)${NC}"
    fi
    
    # 3) 맞춤 파일 복사
    echo "[3/3] 파일 복사 중..."
    sshpass -p "$PASSWORD" scp -o StrictHostKeyChecking=no -o ConnectTimeout=10 \
        "$TEMP_FILE" "${USERNAME}@${SERVER}:${TARGET_DIR}/${TARGET_FILE}" 2>/dev/null
    
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✅ 성공: $SERVER (callback: http://$SERVER:$PORT/v1/callback)${NC}"
        RESULTS[$SERVER]="success"
        ((SUCCESS_COUNT++))
    else
        echo -e "${RED}❌ 실패: $SERVER${NC}"
        RESULTS[$SERVER]="failed"
        ((FAIL_COUNT++))
    fi
done

################################################################################
# 결과 요약
################################################################################
echo ""
echo "============================================================"
echo "배포 결과 요약"
echo "============================================================"

for SERVER in "${SERVERS[@]}"; do
    PORT="${SERVER_PORTS[$SERVER]}"
    if [ "${RESULTS[$SERVER]}" == "success" ]; then
        echo -e "$SERVER → http://$SERVER:$PORT/v1/callback: ${GREEN}✅ 성공${NC}"
    else
        echo -e "$SERVER → http://$SERVER:$PORT/v1/callback: ${RED}❌ 실패${NC}"
    fi
done

echo ""
echo "총 ${#SERVERS[@]}개 중 ${GREEN}${SUCCESS_COUNT}개 성공${NC}, ${RED}${FAIL_COUNT}개 실패${NC}"

if [ $FAIL_COUNT -eq 0 ]; then
    echo -e "\n${GREEN}🎉 모든 서버에 맞춤 배포 완료!${NC}"
    exit 0
else
    echo -e "\n${YELLOW}⚠️  ${FAIL_COUNT}개 서버 배포 실패${NC}"
    exit 1
fi