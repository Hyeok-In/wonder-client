#!/bin/bash
################################################################################
# 여러 서버에 여러 파일/폴더를 배포하는 스크립트
################################################################################

# 배포 설정
USERNAME="hdc"
PASSWORD="1234"

# 배포할 파일/폴더 목록 (원본 경로 = 대상 경로)
# 파일 또는 폴더 경로를 지정 가능 (폴더인 경우 하위 모든 내용 배포)
FILES=(
    "/home/hdc/main_wonder/untitled"
    # "/home/hdc/new_wonder/speaker_player_test.py"
)

# 대상 서버 목록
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
declare -A RESULTS
TOTAL_SUCCESS=0
TOTAL_FAIL=0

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
# 원본 파일/폴더 확인
################################################################################
echo "============================================================"
echo "원본 파일/폴더 확인 중..."
echo "============================================================"

MISSING_ITEMS=0
for ITEM_PATH in "${FILES[@]}"; do
    if [ ! -e "$ITEM_PATH" ]; then
        echo -e "${RED}❌ 파일/폴더를 찾을 수 없습니다: $ITEM_PATH${NC}"
        ((MISSING_ITEMS++))
    else
        if [ -d "$ITEM_PATH" ]; then
            echo -e "${GREEN}✅ [폴더] $ITEM_PATH${NC}"
        else
            echo -e "${GREEN}✅ [파일] $ITEM_PATH${NC}"
        fi
    fi
done

if [ $MISSING_ITEMS -gt 0 ]; then
    echo -e "\n${RED}❌ $MISSING_ITEMS 개의 항목을 찾을 수 없어 배포를 중단합니다.${NC}"
    exit 1
fi

################################################################################
# 배포 시작
################################################################################
echo ""
echo "============================================================"
echo "배포 시작"
echo "============================================================"
echo "배포 항목: ${#FILES[@]}개"
echo "대상 서버: ${#SERVERS[@]}개"
echo ""

################################################################################
# 각 서버에 배포
################################################################################
for SERVER in "${SERVERS[@]}"; do
    echo ""
    echo "============================================================"
    echo -e "${BLUE}[서버] $SERVER${NC}"
    echo "============================================================"
    
    SERVER_SUCCESS=0
    SERVER_FAIL=0
    
    # 서버별 파일/폴더 배포
    for ITEM_PATH in "${FILES[@]}"; do
        echo ""
        
        # 파일인지 폴더인지 확인
        if [ -d "$ITEM_PATH" ]; then
            # 폴더인 경우
            echo -e "${YELLOW}[폴더] $(basename "$ITEM_PATH")${NC}"
            echo "  → $ITEM_PATH"
            
            PARENT_DIR=$(dirname "$ITEM_PATH")
            
            # 1) 상위 디렉토리 생성
            echo "  [1/2] 디렉토리 생성: $PARENT_DIR"
            sshpass -p "$PASSWORD" ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 \
                "${USERNAME}@${SERVER}" "mkdir -p ${PARENT_DIR}" 2>/dev/null
            
            if [ $? -ne 0 ]; then
                echo -e "  ${YELLOW}[경고] 디렉토리 생성 실패 (이미 존재할 수 있음)${NC}"
            fi
            
            # 2) 폴더 전체 복사 (rsync 사용 또는 scp -r)
            echo "  [2/2] 폴더 복사 중..."
            
            # rsync가 있으면 rsync 사용 (더 효율적)
            if command -v rsync &> /dev/null; then
                sshpass -p "$PASSWORD" rsync -avz -e "ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10" \
                    "$ITEM_PATH" "${USERNAME}@${SERVER}:${PARENT_DIR}/" 2>/dev/null
            else
                # rsync가 없으면 scp -r 사용
                sshpass -p "$PASSWORD" scp -r -o StrictHostKeyChecking=no -o ConnectTimeout=10 \
                    "$ITEM_PATH" "${USERNAME}@${SERVER}:${PARENT_DIR}/" 2>/dev/null
            fi
            
            if [ $? -eq 0 ]; then
                echo -e "  ${GREEN}✅ 성공${NC}"
                RESULTS["${SERVER}:${ITEM_PATH}"]="success"
                ((SERVER_SUCCESS++))
            else
                echo -e "  ${RED}❌ 실패${NC}"
                RESULTS["${SERVER}:${ITEM_PATH}"]="failed"
                ((SERVER_FAIL++))
            fi
            
        else
            # 파일인 경우
            echo -e "${YELLOW}[파일] $(basename "$ITEM_PATH")${NC}"
            echo "  → $ITEM_PATH"
            
            TARGET_DIR=$(dirname "$ITEM_PATH")
            
            # 1) 디렉토리 생성
            echo "  [1/2] 디렉토리 생성: $TARGET_DIR"
            sshpass -p "$PASSWORD" ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 \
                "${USERNAME}@${SERVER}" "mkdir -p ${TARGET_DIR}" 2>/dev/null
            
            if [ $? -ne 0 ]; then
                echo -e "  ${YELLOW}[경고] 디렉토리 생성 실패 (이미 존재할 수 있음)${NC}"
            fi
            
            # 2) 파일 복사
            echo "  [2/2] 파일 복사 중..."
            sshpass -p "$PASSWORD" scp -o StrictHostKeyChecking=no -o ConnectTimeout=10 \
                "$ITEM_PATH" "${USERNAME}@${SERVER}:${ITEM_PATH}" 2>/dev/null
            
            if [ $? -eq 0 ]; then
                echo -e "  ${GREEN}✅ 성공${NC}"
                RESULTS["${SERVER}:${ITEM_PATH}"]="success"
                ((SERVER_SUCCESS++))
            else
                echo -e "  ${RED}❌ 실패${NC}"
                RESULTS["${SERVER}:${ITEM_PATH}"]="failed"
                ((SERVER_FAIL++))
            fi
        fi
    done
    
    # 서버별 요약
    echo ""
    echo "-----------------------------------"
    echo -e "서버 $SERVER: ${GREEN}성공 $SERVER_SUCCESS${NC} / ${RED}실패 $SERVER_FAIL${NC}"
    echo "-----------------------------------"
    
    ((TOTAL_SUCCESS += SERVER_SUCCESS))
    ((TOTAL_FAIL += SERVER_FAIL))
done

################################################################################
# 결과 요약
################################################################################
echo ""
echo "============================================================"
echo "배포 결과 상세"
echo "============================================================"

for SERVER in "${SERVERS[@]}"; do
    echo ""
    echo -e "${BLUE}[$SERVER]${NC}"
    for ITEM_PATH in "${FILES[@]}"; do
        ITEM_NAME=$(basename "$ITEM_PATH")
        ITEM_TYPE="[파일]"
        if [ -d "$ITEM_PATH" ]; then
            ITEM_TYPE="[폴더]"
        fi
        
        if [ "${RESULTS[${SERVER}:${ITEM_PATH}]}" == "success" ]; then
            echo -e "  $ITEM_TYPE $ITEM_NAME: ${GREEN}✅ 성공${NC}"
        else
            echo -e "  $ITEM_TYPE $ITEM_NAME: ${RED}❌ 실패${NC}"
        fi
    done
done

echo ""
echo "============================================================"
echo "최종 요약"
echo "============================================================"
echo "총 작업: $((${#SERVERS[@]} * ${#FILES[@]}))개"
echo -e "${GREEN}성공: $TOTAL_SUCCESS${NC}"
echo -e "${RED}실패: $TOTAL_FAIL${NC}"

if [ $TOTAL_FAIL -eq 0 ]; then
    echo -e "\n${GREEN}🎉 모든 항목이 모든 서버에 배포 완료!${NC}"
    exit 0
else
    echo -e "\n${YELLOW}⚠️  $TOTAL_FAIL 개의 작업이 실패했습니다.${NC}"
    exit 1
fi