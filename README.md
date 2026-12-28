# DAI

프로젝트별 작업 검증과 Git 커밋 규칙을 여러 AI 에이전트에서 공유한다. Git과 Python 3.11 이상이 필요하다.
셸에서 `python`과 `git`을 모두 실행할 수 있어야 한다.
DAI의 표준 입출력과 텍스트 파일은 UTF-8을 사용한다. 설정과 작업 지침도 UTF-8로 저장한다.
외부 검사 명령의 출력은 원본 그대로 로그에 보관하고, 화면에는 UTF-8로 읽어 표시한다.

### 다른 환경에서 사용하기

- Git 훅과 에이전트가 실행되는 환경에서도 `python`이 Python 3.11 이상을 가리켜야 한다.
  `python --version`과 `git --version`으로 확인한다. Git 커밋에는 사용자 이름과 이메일 설정이 필요하다.
- 일반 Git 작업 트리에서 설치한다. Git 공용 디렉터리와 훅 경로에 쓰기 권한이 필요하다.
  같은 이름의 훅이나 `dai` 별칭이 이미 있으면 충돌을 먼저 해결한다.
- 다른 PC에서 복제한 뒤에는 배포 ZIP으로 다시 설치하고 `git dai doctor`를 실행한다.
  검사 명령에 필요한 도구와 SDK는 프로젝트별로 준비한다. 검증 명령을 검토하고 작업 트리마다 신뢰를 승인한다.
- [DAI compatibility](https://github.com/Minusi/DAI/actions/workflows/compatibility.yml)는 Windows, Ubuntu, macOS에서
  Python 3.11과 최신 안정 3.x로 테스트한다. 실제 ZIP 설치, 복제본, 연결 작업 트리, 줄바꿈과
  사용자 지정 훅 경로를 검사한다. 릴리스 초안을 만들거나 발행하지 않는다.

## 버전 정책

`main`의 `VERSION`은 `0.0.0-dev`로 유지한다. GitHub Actions에서 릴리스 초안을 만들 때 번호를
입력하면 배포 ZIP 안의 `VERSION`에만 기록된다. 설치할 때는 릴리스에 첨부된 ZIP을 사용한다.
개발 버전은 모든 사전·정식 릴리스보다 낮게 취급하며 배포 번호로 사용할 수 없다.

이전에 임시 버전 번호로 설치한 프로젝트는 기존 에이전트와 업데이트 원본 옵션을 유지해
개발 소스의 설치기를 한 번 다시 실행한다. 이전 설치본은 개발 버전 표기를 인식하지 못한다.
기존 프로젝트 설정은 유지된다.

## 설치

1. [릴리스](https://github.com/Minusi/DAI/releases)에서 **DAI 설치 도우미**(`DAI-Setup-X.Y.Z.pyz`)를 내려받아 연다.
2. Git 프로젝트의 최상위 폴더와 에이전트를 선택하고 **설치**를 누른다.
3. 설치가 끝나면 사용하는 에이전트에서 훅을 검토하고 승인한 뒤 새 세션을 시작한다.

파일이 열리지 않으면 다운로드 폴더의 터미널에서 `python -I DAI-Setup-0.1.0.pyz`처럼 받은 파일 이름으로 실행한다.
도우미는 해당 버전의 ZIP과 체크섬을 GitHub에서 받아 검증하고, 임시 폴더에서 설치한 뒤 `git dai doctor`를 실행한다.
창을 표시할 수 없는 환경에서는 터미널에서 경로와 에이전트를 선택할 수 있다.

### 직접 설치

DAI 루트에서 대상 저장소의 루트 경로를 지정한다.

```sh
python -I install.py /path/to/project --agent codex --dry-run
python -I install.py /path/to/project --agent codex
```

| 옵션 | Git으로 공유할 파일 | 자동 호출 |
| --- | --- | --- |
| `--agent generic` | `.dai/`의 설정 파일 세 개와 프로젝트 작업 지침 | Git 훅과 `git dai begin` |
| `--agent codex` (기본) | 공통 설정과 `.codex/hooks.json`, `.codex/hooks/commit.py` | Git, 로컬 Codex |
| `--agent claude` | 공통 설정과 `.claude/settings.json` | Git, Claude Code |

여러 에이전트를 사용하면 `--agent codex --agent claude`처럼 함께 지정한다.
설치 후 대상 프로젝트에서 `git dai doctor`로 확인한다. 에이전트에서 훅을 검토하고 신뢰한 뒤 새 세션을 시작한다.
진단은 설치할 때 선택한 에이전트의 설정 파일과 두 이벤트의 명령 등록을 각각 확인한다.
파일이나 명령이 누락되거나 같은 명령이 중복되면 실패한다. Codex의 경우 `/hooks`에서 신뢰 상태를 확인한다. 진단 결과의 시간은 해당 작업 트리에서 관측한 마지막 이벤트 기준이다.

**새로 복제하면 한 번 다시 설치해야 한다.** 실행 코드와 설치 파일 목록은 Git 공용 디렉터리의 `dai/`에,
세션 기록과 최근 실행 시각은 각 작업 트리의 Git 디렉터리 내 `dai-state/`에 저장한다.
저장소 로컬에만 `git dai` 별칭과 메시지 훅 두 개를 설치한다. 기존 훅 경로를 변경하지 않는다.
별칭이나 같은 이름의 훅이 충돌하면 덮어쓰지 않는다. 사용자 지정 훅 경로를 Git에서 추적하면 실행 파일 두 개도 변경 목록에 보일 수 있다.

## GitHub Releases 설치와 업데이트

[릴리스](https://github.com/Minusi/DAI/releases)에서 `DAI-X.Y.Z.zip`과 `SHA256SUMS`를 받고
체크섬과 배포 출처를 확인한 뒤 ZIP을 풀어 설치한다. GitHub가 자동 생성하는 소스 압축 파일과 구분한다.
배포 ZIP의 `REPOSITORY`가 업데이트 원본이다. 압축을 푼 폴더는 설치 후 없어도 된다.

이전 버전과 로컬 설치본은 같은 에이전트 옵션으로 한 번 전환한다. 아래 두 방법 중 하나를 사용한다.

```sh
# 릴리스 ZIP을 푼 폴더에서
python -I install.py /path/to/project --agent codex

# 로컬 소스에서 설치하고 향후 GitHub 릴리스를 받으려면
python -I install.py /path/to/project --agent codex --github Minusi/DAI
```

설치 버전과 업데이트 원본은 Git 공용 디렉터리의 `dai/update.json`에 저장한다.
프로젝트 설정에는 배포 저장소를 지정하지 않는다.
공개 저장소에는 인증이 필요 없다. 비공개 저장소는 선택적으로 `DAI_GITHUB_TOKEN` 환경 변수에
해당 저장소의 Contents 읽기 권한을 가진 토큰을 제공한다. 설정 파일에 토큰을 쓰지 않는다.

```toml
[update]
mode = "auto"
channel = "stable"
check_interval_hours = 6
# channel = "pinned"로 설정한 경우에만 아래 값을 추가한다.
# version = "1.2.3"
```

기존 프로젝트에 이 섹션이 없으면 위 기본값을 사용한다. 마지막 확인 후 **6시간이 지난 다음 작업 시작 시**
Codex와 Claude Code의 `UserPromptSubmit` 또는 `git dai begin`에서 확인한다.
컴퓨터가 대기 중일 때 별도 예약 작업을 실행하지 않는다. Git 커밋 훅은 GitHub에 접속하지 않는다.
개발 설치본의 기본 채널에서 첫 릴리스가 보이지 않으면 `git dai update --check`는
접근 가능한 릴리스가 없다고 안내한다. 저장소 접근 권한도 확인한다.
개발판 `0.0.0-dev`에서 배포판으로 전환할 때는 모든 채널에서 수동 설치가 필요하다.
이전 배포판보다 로컬 개발판에 기능이 더 많을 수 있으므로 릴리스 내용을 확인하고 `git dai update`로 전환한다.

| 모드 | 동작 |
| --- | --- |
| `auto` | 채널별 허용 범위에서 자동 업데이트하고 수동 전환이 필요한 새 버전은 안내한다. |
| `notify` | 주기적으로 확인하고 수동 업데이트를 안내한다. |
| `manual` | 명시적인 업데이트 명령만 허용한다. |
| `disabled` | GitHub 및 로컬 원본 조회와 업데이트를 끈다. `git dai version`은 설치 정보만 표시한다. |

| 채널 | 조회 범위 | `auto`에서 자동 설치하는 버전 |
| --- | --- | --- |
| `stable` (기본값) | GitHub 최신 정식 릴리스 | 같은 메이저·마이너의 정식 버전 간 패치 |
| `preview` | 최근 100개 중 사전 릴리스까지 포함 | 같은 메이저에서 현재보다 높은 패치·마이너·사전 릴리스 및 사전 릴리스에서 정식 버전으로의 전환 |
| `pinned` | `version`으로 지정한 버전 | 지정한 버전이 같은 메이저·마이너의 정식 패치일 때만 적용 |

`preview`는 `0.x`에서도 같은 기준을 적용한다. 예를 들어 `0.1.0`에서 `0.2.0-beta.1`을 거쳐
`0.2.0`으로 자동 업데이트할 수 있다. GitHub에서 사전 릴리스로 표시한 일반 버전 태그도 포함한다.
초안은 제외하며 같은 버전을 다시 설치하거나 낮은 버전으로 업데이트하지 않는다.

새 메이저 버전은 수동으로만 전환한다. 예를 들어 `preview`에서 현재 `1.2.0`이고 `1.5.0-rc.1`과
`2.0.0`이 함께 공개됐다면 `1.5.0-rc.1`까지 자동 설치하고 `2.0.0`은 알림으로 표시한다.
수동 명령은 채널에서 조회한 가장 높은 버전을 대상으로 하므로 `git dai update --dry-run`으로 먼저 확인한다.

```sh
git dai version           # 현재 버전과 캐시된 조회 결과
git dai update --check    # 즉시 버전 확인
git dai update --dry-run  # 배포 파일을 검증하고 변경 예정 파일 확인
git dai update            # 업데이트 적용
git dai rollback          # 이전 GitHub 설치본으로 복원
git dai doctor            # 설치 파일과 훅 상태 확인
```

GitHub 업데이트와 롤백은 모든 작업 트리의 최근 세션을 확인한다. 프롬프트 제출, 작업 시작, 커밋 시도 등으로
세션 파일이 갱신된 뒤 24시간 동안 적용을 미룬다. 그 이후에는 기록을 보존하되 적용을 막지 않는다.
중복 설치를 막기 위해 Git 공용 디렉터리에서 잠금을 사용한다.
네트워크 장애와 검증 오류가 있어도 기존 훅은 계속 실행한다. GitHub의 변경 불가 릴리스 여부와
각 첨부 파일의 SHA-256, 배포 체크섬, ZIP 안의 저장소와 버전을 확인한다.
설정과 에이전트 연결 파일은 그대로 두고 실행 코드만 교체한다. 연결 파일 변경이나 로컬 편집이 감지되면
수동으로 검토하고 설치기를 다시 실행한다. 업데이트 후 진단이 실패하면 직전 설치본으로 복구한다.
수동 롤백한 버전은 자동 재설치하지 않는다. 다시 적용하려면 명시적으로 업데이트한다.

### 로컬 개발 원본

릴리스 ZIP이 아닌 소스에서 `--github` 없이 설치하면 기존 로컬 모드가 유지된다.
원본 폴더의 `VERSION`이 높거나 양쪽이 모두 `0.0.0-dev`이면서 설치기와 `kit/`의 파일 구성이나
내용이 바뀌면 안내한다. `git dai update --dry-run`으로 확인한 뒤 `git dai update`로 설치기를 실행한다.
원본에서 사라진 실행 모듈은 설치 목록과 파일 내용이 모두 일치할 때만 제거한다.
직접 편집한 파일이 있으면 충돌을 알리고 중단한다. 미리보기의 `remove` 항목으로 제거 대상을 확인할 수 있다.
미커밋 변경도 포함되므로 신뢰하는 원본을 사용한다. GitHub의 자동 설치와 롤백은 이 모드에 적용되지 않는다.

## 다른 에이전트 연결

작업 전에 고유한 작업 ID로 시작하고, 변경 내용을 검토한 뒤 해당 작업의 파일 경로만 지정한다.
시작 명령이 출력한 정책을 에이전트에 전달한다.

```sh
git dai begin task-42
git dai new --session task-42 -m "[문서][설치] 설치 절차 수정" -- README.md
git dai end task-42
```

피드백으로 직전 작업을 보완할 때는 `new` 대신 `amend`를 쓴다.
작업 후 변경이 남아 있으면 `end`가 재확인을 요청한다.
`UserPromptSubmit`과 `Stop` 이벤트를 JSON으로 전달할 수 있는 도구는 `git dai hook`을 호출할 수도 있다.
입력에는 `hook_event_name`, `session_id`가 필요하다. 출력의 `additionalContext`와 `decision`을 호출 측에서 처리한다.

## 프로젝트 설정

신규 설치는 프로젝트 루트에 다음 구조를 만든다.

```text
.dai/
├── config.toml          # 작업 지침 사용 여부, 진단, 업데이트
├── commit.toml          # 자동 커밋, amend, 커밋 메시지 규칙
├── verification.toml    # 프로젝트별 검사와 실행 조건
└── policies/            # 프로젝트 작업 지침 (처음에는 비어 있음)
```

검증 파일은 안내 주석으로 시작한다. 프로젝트 설정과 작업 지침은 Git으로 공유할 수 있다.
Git은 빈 디렉터리를 추적하지 않으므로 첫 Markdown 파일을 추가하면 지침도 함께 공유된다.
기존 프로젝트는 업데이트와 재설치 후에도 현재 설정을 유지한다.

### 작업 결과 보고

DAI는 작업을 시작할 때 에이전트에게 보고 지침을 전달한다. `git dai new`와 `git dai amend`는
성공하면 커밋 ID, 변경 파일과 상태, 이번 실행의 검증 집계를 출력한다. 별도 명령은 필요 없다.
첫 커밋은 빈 트리와 비교하고, amend는 교체 직전 커밋과 비교한다. 실패한 검사는 기존 오류와 로그 경로를 표시한다.
AI는 현재 대화에서 요청한 형식과 분량을 우선하고 필요한 항목만 골라 답한다. 보고 누락으로 작업을 차단하지 않는다.

설정 파일은 선택 사항이다. DAI는 기본으로 보고를 켜고 `default` 스타일을 사용한다.
프로젝트 공통 설정은 `.dai/reporting.toml`에, 개인 설정은 홈 폴더의 `~/.dai/reporting.toml`에 둔다.
Windows 개인 경로는 `%USERPROFILE%\.dai\reporting.toml`이다. **개인 설정이 같은 항목의 프로젝트 값보다 우선한다.**
아래 개인 설정은 프로젝트의 `enabled` 값을 유지하면서 스타일만 바꾼다.

```toml
[reporting]
style = "tui"
```

- `default`는 기본 파일 목록을 제공하고 표현 형식은 AI에 맡긴다.
- `tui`는 새 파일, 삭제, 이름 변경 또는 여러 파일의 변경을 상태가 붙은 트리로 보여준다.
  하나의 파일만 수정하면 경로를 한 줄로 표시한다. 파일 목록은 최대 60개이며 집계는 전체 변경 기준이다.
- `custom`은 아래와 같이 AI의 최종 답변에 적용할 표현 지침을 지정한다. 터미널에는 기본 목록을 출력한다.

```toml
[reporting]
enabled = true
style = "custom"

[reporting.custom]
instructions = "변경 파일을 표로 정리하고 실패한 검사의 원인을 먼저 설명한다."
```

`[reporting]`의 `enabled = false`는 보고 지침과 추가 출력만 끈다. 적용된 스타일과 설정 경고는
`git dai doctor`에서 확인한다. 설정 파일은 UTF-8 일반 파일로 최대 16 KiB, 지침은 최대 4,000자다.
지침은 에이전트에게 전달되므로 공유 설정을 검토하고 비밀 정보는 넣지 않는다.

### 프로젝트 작업 지침

`.dai/policies/` 바로 아래에 UTF-8 Markdown 파일을 추가한다. 예를 들어
`.dai/policies/10-coding.md`를 다음처럼 작성할 수 있다.

```markdown
# 코드 작성 규칙

- 공개 API를 변경하면 같은 작업에서 호출부와 테스트를 함께 갱신한다.
- 엔진에서 생성한 파일은 직접 수정하지 않는다.
```

- Codex와 Claude Code는 요청 시작 시, 다른 에이전트는 `git dai begin` 실행 시 지침을 다시 읽는다.
  별도 파일 목록이나 재설치가 필요 없다. CLI 연동에서는 출력한 지침을 에이전트에 전달한다.
- 파일 이름순으로 각 지침을 한 번씩 전달한다. 순서가 중요하면 `10-coding.md`, `20-architecture.md`처럼
  숫자를 붙인다. 숨김 파일, 빈 문서, 하위 디렉터리와 Markdown 이외의 파일은 읽지 않는다.
- DAI 공통 정책은 Git 내부의 `dai/policies/commit.md`에 유지된다. 프로젝트 문서는 보충 지침이며
  커밋 및 검증 보호 규칙을 변경하지 않는다. 자동 커밋을 꺼도 프로젝트 지침은 계속 전달된다.
- 문서 내용은 에이전트에 전달되므로 공유된 변경을 검토하고 비밀 정보를 넣지 않는다.
  `git dai doctor`로 읽은 파일 이름과 오류를 확인한다. 링크 파일과 UTF-8로 읽을 수 없는 파일은
  전달에서 제외하고 경고한다. 정상적인 문서와 공통 지침은 계속 전달된다.

프로젝트 지침만 끄려면 `.dai/config.toml`의 아래 값을 `false`로 변경한다.
기존 설정에 이 섹션이 없으면 기본값은 `true`다.

```toml
[policies]
enabled = true
```

### 기존 설정 전환

대상 프로젝트 안에서 실행한다. 기존 `.dai.toml`도 계속 지원한다.
커밋 설정 분리를 지원하지 않는 설치본은 새 구조를 읽을 수 없다. 변경을 공유하기 전에 함께 사용하는 설치본도 먼저 업데이트한다.

```sh
git dai version
git dai migrate --dry-run
git dai migrate
git status --short
```

- 미리보기는 설정을 파싱하고 변경할 경로를 출력한다. 적용하면 `.dai.toml`의 일반 설정은
  `.dai/config.toml`로, `[commit]`과 `[commit.message]`는 `.dai/commit.toml`로 옮긴다.
  `[verification]`과 `[checks.*]`는 `.dai/verification.toml`로 옮긴다.
  기존 `.dai/config.toml`에 포함된 커밋 및 검증 규칙도 같은 명령으로 분리한다. 기존 프로젝트 지침은 보존한다.
- 검증 규칙이 없으면 안내 주석만 담은 파일을 만든다. 기존 검증 파일이 있으면 겹치지 않는 섹션을 보존한다.
  기본 설정 파일이 두 개이거나 커밋 또는 검증 섹션이 중복되면 작업을 중단한다. 이미 전환된 상태에서는 아무것도 변경하지 않는다.
- 전환 전후의 설정값과 검증 설정의 신뢰 기준이 일치하는지 비교하고 적용 후 `git dai doctor`를 실행한다.
  파일 기록 또는 진단에 실패하면 원래 설정을 복원한다. 등록된 빌드나 테스트는 실행하지 않는다.
  복원까지 실패하면 해당 작업 트리의 Git 디렉터리 아래 `dai-state/migration-backup/`에 복구하지 못한 원본을 보존한다.
  오류에 표시된 위치를 확인하고 원래 경로로 복구한 뒤 백업 폴더를 별도로 옮겨야 다시 전환할 수 있다.
- 작업 폴더의 최신 내용을 사용한다. Git 인덱스와 커밋은 변경하지 않는다.
  변경 사항을 검토한 뒤 기존 파일 삭제와 새 파일 추가를 함께 커밋한다.

### 커밋 정책

`.dai/commit.toml`에 기존 섹션 이름을 유지한다. 예를 들어 게임 프로젝트에서는 다음과 같이 설정한다.

```toml
[commit]
enabled = true
auto_commit = true
auto_amend = true

[commit.message]
format = "[{part}][{category}] {summary}"
language = "한국어"
suggested_parts = ["문서", "엔진", "게임", "프로젝트"]
example_category = "탄막"
example_summary = "탄막 프레임워크 내용 수정"
allow_custom_parts = true
```

제목에 `{part}`, `{category}`, `{summary}`를 각각 한 번씩 쓰고 요약으로 끝낸다.
`language`는 AI 작성 지침이다. Git은 형식과 선택적으로 파트 목록을 검사한다.
`commit.enabled = false`는 자동 커밋과 제목 검증을 모두 끈다.
`commit.auto_commit = false`는 자동 커밋만 끈다.

시작 전에 변경된 파일은 통째로 제외한다. 작업 중 같은 파일에 사용자 변경이 섞였는지는 직접 확인해야 한다.
HEAD가 바뀌거나 병합 등이 진행 중이면 자동 커밋을 중단한다. 자동 amend는 해당 작업 트리의 마지막 DAI 커밋에 한정한다.
원격 추적 브랜치나 태그에 포함된 커밋은 거부한다. 로컬에서 확인할 수 없는 push는 감지하지 못한다.
수동 Git 명령에는 AI용 보호 조건이 적용되지 않는다.

## 작업 검증

검증 설정이 없으면 기존 커밋 흐름을 유지한다. 아래 예시는 Python 프로젝트에서 문법을 확인한 뒤 테스트를 실행한다.
프로젝트의 `.dai/verification.toml`에 추가하고 실제 테스트 경로와 명령에 맞춰 수정한다.

```toml
[verification]
enabled = true
scope = "dai"
max_retries = 3
fail_fast = true

[checks.syntax]
command = "python"
args = ["-I", "-m", "compileall", "-q", "src"]
include = ["src/**/*.py"]
exclude = ["src/generated/**"]
timeout = 60

[checks.test]
command = "python"
args = ["-I", "-m", "unittest", "discover", "-s", "tests"]
working_directory = "."
include = ["**/*.py", "pyproject.toml"]
depends_on = ["syntax"]
timeout = 300
required = true
```

언리얼 프로젝트에서 기존 빌드 스크립트를 호출하려면 다음과 같은 검사를 정의한다.
스크립트는 저장소에 포함하고 실패할 때 0이 아닌 종료 코드를 반환해야 한다.

```toml
[checks.build]
command = "powershell.exe"
args = ["-NoProfile", "-File", "Scripts/Build.ps1"]
include = ["**/*.cpp", "**/*.h", "**/*.cs", "**/*.uproject", "**/*.uplugin", "Scripts/Build.ps1"]
timeout = 900
```

변경한 C++ 파일만 읽는 린트는 다음처럼 복사 범위를 줄일 수 있다. 이 예시에서 헤더 하나를 수정하면
검사 폴더에는 해당 헤더와 실행 스크립트 두 파일만 준비된다. 변경 전 원본은 별도 임시 경로로 제공한다.

```toml
[checks.class_member_order]
command = "python"
args = ["-E", "-P", "-B", "-X", "utf8", "Tools/Lint/class_member_order.py"]
include = ["Source/**/*.h", "Source/**/*.cpp"]
snapshot = "changed"
additional_files = ["Tools/Lint/class_member_order.py"]
changes = true
```

기존 단일 설정 파일에 검증 규칙이 들어 있다면 `git dai migrate`로 분리할 수 있다.

### 검토와 실행

```sh
git dai verify --list       # 명령, 인자, 조건 확인
git dai verify --dry-run    # 변경 경로에 맞는 검사 순서 미리보기
git dai verify --trust      # 검토한 검증 설정을 이 작업 트리에서 신뢰
git dai verify              # 현재 작업 폴더의 변경 기준
git dai verify test         # 특정 검사와 선행 검사
git dai verify --all        # 활성 검사 전체
git dai verify --report     # 최근 결과, 트리 ID와 로그 경로
```

**실행 전 명령과 저장소 코드를 함께 검토한다.** 검증 설정이 바뀌면 다시 신뢰해야 한다. 실행할 검사가 없는 경우 신뢰 승인을 요구하지 않는다.
신뢰 기록은 검증 설정에만 적용되며 호출되는 스크립트나 프로젝트 코드의 변경은 감지하지 않는다.
검사는 사용자 권한으로 실행된다. 임시 폴더는 보안 격리 환경이 아니다.
로그에 민감한 데이터를 출력하지 않도록 주의한다. 실행별 전체 출력과 보고서는 해당 작업 트리의
Git 디렉터리 아래 `dai-state/verification/`에 로컬로 남는다. 실패 시 출력 끝부분과 로그 경로를 전달한다.

### 검사 선택과 실패 처리

- `[checks.이름]`마다 실행 파일 `command`를 지정한다. 인자는 `args` 배열로 전달한다.
  기본 작업 폴더는 임시 프로젝트 루트다. `working_directory`는 그 아래의 상대 경로로 지정한다.
- `include` 기본값은 모든 파일이다. `exclude`는 같은 검사에서 일치한 파일을 제외한다.
  프로젝트 루트 기준으로 대소문자를 구분하며 `/`로 경로를 나눈다. `*`는 한 경로 요소 안에서,
  `**`는 디렉터리 0개 이상에 걸쳐 일치한다. 삭제 파일과 이름 변경 전후 경로도 검사한다.
- `snapshot = "full"`은 기본값으로 커밋 후보 전체를 임시 폴더에 복사한다.
  `snapshot = "changed"`는 `include`와 `exclude`를 적용한 변경 파일 중 후보에 남아 있는 파일만 복사한다.
  삭제만 있거나 대상이 비어 있어도 전체 복사로 전환하지 않는다. `--all`과 검사 이름 지정도 이 범위를 유지한다.
- `additional_files`는 `changed` 검사에서만 쓸 수 있는 프로젝트 기준 경로 또는 패턴 목록이다.
  예를 들어 `["Tools/Lint/**", "config.json"]`은 변경 여부와 무관하게 후보에서 일치하는 파일을 추가한다.
  이 목록은 실행 조건이나 변경 목록을 늘리지 않는다. 작업 폴더와 실행 스크립트가 복사 범위에 포함되도록 설정한다.
  `git dai verify --report`의 `changed snapshot`은 추가 파일을 포함한 검사 폴더 입력 수다.
- 검사별로 `changes = true`를 지정하면 `DAI_CHANGES` 환경 변수에 임시 UTF-8 JSON 파일의 절대 경로를 전달한다.
  변경 정보 전달과 복사 범위는 독립적으로 설정할 수 있다.
  기본값은 꺼짐이다. 파일은 검증 중에만 유효하며 별도 Git 저장소 접근 없이 읽을 수 있다.
  `version`은 1, `base`는 비교한 HEAD(첫 커밋이면 null), `tree`는 검증 후보 트리다.
  `files`에는 해당 검사의 경로 조건에 맞는 변경만 담긴다. `--all`도 검사 선택만 확대한다.
  - `status`는 Git 상태(A/M/D/R/T), `path`는 프로젝트 상대 경로, `old_path`는 이전 경로(신규면 null)다.
    Git이 감지한 이름 변경은 한 항목이며 어느 한 경로라도 일치하면 포함한다.
  - `before`는 이전 Git 원본, `after`는 후보 체크아웃의 절대 경로다. 없거나 일반 파일이 아니거나 복사 범위 밖이면 null이다.
    `matches_after`는 새 경로가 검사에 포함되는 일반 파일일 때만 참이다.
  - `hunks`의 `old`와 `new`는 각각 Git의 문맥 없는 diff에 표시되는 `[시작 줄, 줄 수]`다.
    줄 번호는 1부터 시작하며 줄 수가 0이면 삽입 지점 직전 줄을 표시한다. 바이너리나 내용이 같은 이동은 빈 배열이다.
    새 위반만 판정하려면 검사기가 변경 전후를 비교한다. 수동 검증은 작업 폴더, DAI 커밋은 지정한 경로만 비교한다.
- 검사는 순차 실행한다. `depends_on`은 경로 조건과 무관하게 선행 검사를 한 번만 실행한다.
  순환 참조와 알 수 없는 이름은 거부한다. `enabled = false`인 검사는 실행하지 않는다.
- 기본 제한 시간은 300초다. 종료 코드 0은 성공이다. 필수 검사 실패, 실행 오류, 시간 초과,
  선행 검사 실패로 인한 필수 검사 생략은 커밋을 차단한다. `required = false`인 검사만 실패하면 경고로 끝난다.
  `fail_fast = false`이면 실패 후에도 독립적인 검사를 계속한다. 일치하는 검사가 없으면 생략하고 진행한다.
- DAI는 실패 결과를 에이전트에 반환한다. 에이전트가 원인을 수정한 뒤 다시 커밋을 요청한다.
  기본 한도는 작업별 최초 시도와 재시도 3회다. 한도에 도달하면 커밋을 보류하고 종료 훅의 추가 독촉도 멈춘다.
  수동 검사와 신뢰 승인 대기는 이 한도에 포함되지 않는다.
- 검증 실패나 승인 대기 후 같은 대화의 다음 요청에서 작업을 이어갈 수 있다. CLI는 같은 작업 ID로
  `git dai begin`을 다시 실행한다. 실패 당시와 HEAD, 브랜치, 검증 규칙, 지정한 파일 전체의 내용과
  스테이징 상태가 일치해야 한다. 이전에 실패한 파일은 재개한 작업에서 직접 경로를 지정할 때만 허용한다.
  다른 작업의 변경이나 중간에 편집된 파일은 기존 변경으로 보호한다.

### 커밋 대상과 실행 환경

기본 `scope = "dai"`는 `git dai new`와 `git dai amend`에 적용된다.
DAI는 HEAD에 지정한 경로만 반영한 임시 Git 인덱스를 만들고 검증한다.
다른 파일의 스테이징 상태를 보존하고, 커밋 직전 `commit-msg`에서 실제 Git 트리와 검증 대상을 다시 대조한다.
수동 `git dai verify`는 미추적 파일을 포함한 작업 폴더 기준이다. 수동 결과는 커밋 때 재사용하지 않는다.

일반 Git 커밋도 검사하려면 `scope = "all"`을 설정하고 기존 에이전트 및 업데이트 원본 옵션으로 설치기를 다시 실행한다.
`git dai doctor`로 `pre-commit` 훅을 확인한다. 기존 훅과 충돌하면 덮어쓰지 않는다.
일반 커밋은 Git이 준비한 인덱스에서 검증 규칙과 검사 대상을 함께 읽는다.
커밋 후보에 검증 설정이 없는 로컬 전용 설치는 작업 폴더의 설정을 사용한다.
DAI 커밋에서 후보와 작업 폴더의 검증 설정이 다르면 중단한다.
Git의 로컬 훅을 건너뛴 커밋에는 적용되지 않는다.

검사는 후보 파일을 복사한 임시 폴더에서 실행한다. 원래 작업 폴더의 Git 메타데이터, 무시된 빌드 산출물,
로컬 의존성 폴더, 서브모듈 내부 파일은 자동 복사하지 않는다. 필요한 도구는 PATH에 두거나 절대 경로를 지정하고
필요한 의존성 준비는 선행 검사에 포함한다. 전체 검사는 하나의 폴더를 공유하고, 부분 검사는 복사 대상 파일 집합이
같을 때만 서로 폴더를 공유한다. 선행 검사 산출물이 필요하면 두 검사가 같은 폴더를 쓰도록 설정한다.
복사한 입력 파일을 검사가 수정하거나 삭제하면 검증을 중단한다. 커밋 직전에는 전체 후보 트리의 일치 여부를 확인한다.

## 릴리스 만들기

1. 첫 발행 전에 저장소 Settings → General → Releases에서 [Enable release immutability](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes)를 켠다.
   설정 이후 발행한 릴리스에만 적용된다. 업데이터는 변경 가능한 배포본을 거부한다.
2. 배포할 코드와 릴리스 노트를 `main`에 올린다. 첫 배포에는 `release-notes/unreleased.md`를 사용할 수 있다.
   이후에는 `release-notes/v1.2.3.md` 또는 `release-notes/v1.2.3-rc.1.md`처럼 버전별 파일을 준비한다.
3. [Actions → Release DAI](https://github.com/Minusi/DAI/actions/workflows/release.yml)에서 **Run workflow**를 누르고 `main`을 선택한다.
   버전은 앞에 `v` 없이 `1.2.3`처럼 입력한다. `1.2.3-alpha.1`, `1.2.3-beta.1`, `1.2.3-rc.1`은 사전 릴리스로 표시된다.
4. Windows와 Ubuntu 테스트가 통과하면 실행 시점의 커밋으로 초안을 만든다. 실행 요약에서 초안 링크를 열고
   대상 커밋, 노트, 사전 릴리스 여부, 설치 도우미와 ZIP, `SHA256SUMS` 검증 결과를 확인한다.
   초안의 설치 링크는 발행 후에 활성화된다.
5. 검토를 마치면 GitHub에서 직접 **Publish release**를 누른다. 태그는 발행할 때 생성된다.

브랜치나 태그를 푸시해도 자동 발행되지 않는다. 같은 버전의 초안, 릴리스 또는 태그가 이미 있거나
직전 정식 릴리스와 동일한 커밋이면 중단한다. 업로드가 실패하면 미완성 초안이 남을 수 있다.
실패한 초안은 발행하지 말고, 같은 번호로 다시 빌드하려면 해당 초안을 확인한 뒤 삭제한다.

### 릴리스 노트

첫 문장에 `DAI v{{VERSION}}`과 이번 버전의 핵심 변화를 적는다. 이어서 `## 새로운 기능`,
`## 개선 사항`, `## 수정 사항`, `## 참고 사항` 중 필요한 항목만 작성한다.
제품 소개와 시스템 요구 사항은 README에서 관리한다.

각 본문 문단과 목록의 마지막 항목 끝에 `<br><br>`를 붙이고 다음 문단 앞에 빈 줄을 한 줄 둔다.
미리보기와 초안 생성 시 이 간격을 자동으로 맞춘다. 제목과 코드 블록에는 태그를 붙이지 않는다.

초안 생성 시 `{{VERSION}}`을 입력한 버전으로 바꾸고 `## 다운로드 및 설치`에 설치 도우미 링크와 사용 방법을 붙인다.
직전 정식 릴리스가 있으면 해당 태그와 실행 커밋을 비교하는 **전체 변경 내역** 링크를 추가한다.
버전별 파일을 우선 사용한다. 아직 발행된 릴리스가 없고 버전별 파일도 없을 때만 `unreleased.md`를 읽는다.
사용할 파일이 없거나 비어 있으면 초안을 만들지 않는다.

`VERSION` 변경 없이 예시 번호로 초안을 미리 보려면 다음 명령을 실행한다.
버전별 파일로 옮긴 뒤에는 `--preview`를 뺀다.

```sh
python -I tools/release_notes.py --repository Minusi/DAI --tag v1.2.3 --preview
```

### 테스트와 패키징

아래 명령으로 로컬에서 테스트하고 예시 버전의 ZIP과 체크섬을 만들 수 있다.

```sh
python -I -m unittest discover -s tests -v
python -I tools/package.py --repository Minusi/DAI --version 1.2.3
```

공통 코드와 정책은 `kit/.harness/`에 있다. 테스트는 임시 Git 저장소와 모의 GitHub 응답을 사용한다.
실제 에이전트의 훅 호출과 GitHub의 배포 결과는 별도로 확인한다.
