# DAI

Git 커밋 규칙을 공통으로 쓰고 AI 에이전트에 맞는 훅만 추가한다. Git과 Python 3.11 이상이 필요하다.
셸에서 `python`과 `git`을 모두 실행할 수 있어야 한다.

## 설치

DAI 루트에서 대상 저장소의 루트 경로를 지정한다.

```sh
python -I install.py /path/to/project --agent codex --dry-run
python -I install.py /path/to/project --agent codex
```

| 옵션 | Git으로 공유할 파일 | 자동 호출 |
| --- | --- | --- |
| `--agent generic` | `.dai.toml` | Git 훅 |
| `--agent codex` (기본) | 공통 설정과 `.codex/hooks.json`, `.codex/hooks/commit.py` | Git, 로컬 Codex |
| `--agent claude` | 공통 설정과 `.claude/settings.json` | Git, Claude Code |

여러 에이전트를 사용하면 `--agent codex --agent claude`처럼 함께 지정한다.
설치 후 대상 프로젝트에서 `git dai doctor`로 확인한다. 에이전트에서 훅을 검토하고 신뢰한 뒤 새 세션을 시작한다.
Codex의 경우 `/hooks`에서 상태를 확인한다. 진단 결과의 시간은 해당 작업 트리에서 관측한 마지막 이벤트 기준이다.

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
프로젝트에서 수정할 수 있는 `.dai.toml`에는 배포 저장소를 지정하지 않는다.
공개 저장소에는 인증이 필요 없다. 비공개 저장소는 선택적으로 `DAI_GITHUB_TOKEN` 환경 변수에
해당 저장소의 Contents 읽기 권한을 가진 토큰을 제공한다. 설정 파일에 토큰을 쓰지 않는다.

```toml
[update]
mode = "auto"
channel = "stable"
check_interval_hours = 6
# channel = "pinned"로 설정한 경우에만 아래 값을 추가한다.
# version = "0.2.0"
```

기존 프로젝트에 이 섹션이 없으면 위 기본값을 사용한다. 마지막 확인 후 **6시간이 지난 다음 작업 시작 시**
Codex와 Claude Code의 `UserPromptSubmit` 또는 `git dai begin`에서 확인한다.
컴퓨터가 대기 중일 때 별도 예약 작업을 실행하지 않는다. Git 커밋 훅은 로컬 캐시만 읽는다.

| 모드 | 동작 |
| --- | --- |
| `auto` | 같은 메이저·마이너의 정식 패치만 자동 적용한다. 나머지는 알림만 표시한다. |
| `notify` | 주기적으로 확인하고 수동 업데이트를 안내한다. |
| `manual` | 명시적인 업데이트 명령만 허용한다. |
| `disabled` | 조회와 업데이트를 끈다. |

`stable`은 GitHub의 최신 정식 릴리스, `preview`는 최근 100개 중 사전 릴리스를 포함한 가장 높은 버전,
`pinned`는 지정한 버전을 조회한다. 사전 릴리스는 수동 적용만 허용하며 자동 다운그레이드는 하지 않는다.

```sh
git dai version           # 현재 버전과 캐시된 조회 결과
git dai update --check    # 즉시 버전 확인
git dai update --dry-run  # 배포 파일을 검증하고 변경 예정 파일 확인
git dai update            # 업데이트 적용
git dai rollback          # 이전 GitHub 설치본으로 복원
git dai doctor            # 설치 파일과 훅 상태 확인
```

작업 중인 세션이 있으면 적용을 미룬다. 중복 설치를 막기 위해 Git 공용 디렉터리에서 잠금을 사용한다.
네트워크 장애와 검증 오류가 있어도 기존 훅은 계속 실행한다. GitHub의 변경 불가 릴리스 여부와
각 첨부 파일의 SHA-256, 배포 체크섬, ZIP 안의 저장소와 버전을 확인한다.
설정과 에이전트 연결 파일은 그대로 두고 실행 코드만 교체한다. 연결 파일 변경이나 로컬 편집이 감지되면
수동으로 검토하고 설치기를 다시 실행한다. 업데이트 후 진단이 실패하면 직전 설치본으로 복구한다.
수동 롤백한 버전은 자동 재설치하지 않는다. 다시 적용하려면 명시적으로 업데이트한다.

### 로컬 개발 원본

릴리스 ZIP이 아닌 소스에서 `--github` 없이 설치하면 기존 로컬 모드가 유지된다.
원본 폴더의 `VERSION`이 높으면 안내하고, `git dai update`로 해당 폴더의 설치기를 실행한다.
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

`.dai.toml`에서 자동 커밋, amend, 제목 형식, 파트, 예시, 진단 기록을 설정한다.
제목에 `{part}`, `{category}`, `{summary}`를 각각 한 번씩 쓰고 요약으로 끝낸다.
`language`는 AI 작성 지침이다. Git은 형식과 선택적으로 파트 목록을 검사한다.
`commit.enabled = false`는 자동 커밋과 제목 검증을 모두 끈다.
`commit.auto_commit = false`는 자동 커밋만 끈다.

시작 전에 변경된 파일은 통째로 제외한다. 작업 중 같은 파일에 사용자 변경이 섞였는지는 직접 확인해야 한다.
HEAD가 바뀌거나 병합 등이 진행 중이면 자동 커밋을 중단한다. 자동 amend는 해당 작업 트리의 마지막 DAI 커밋에 한정한다.
원격 추적 브랜치나 태그에 포함된 커밋은 거부한다. 로컬에서 확인할 수 없는 push는 감지하지 못한다.
수동 Git 명령에는 AI용 보호 조건이 적용되지 않는다.

## 릴리스 만들기

1. 첫 태그를 푸시하기 전에 [GitHub의 변경 불가 릴리스 설정](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes)을 켠다.
   저장소 Settings → General → Releases → Enable release immutability를 사용한다.
   이후 발행한 릴리스에만 적용된다. 변경 가능한 배포본은 업데이터가 거부한다.
2. 루트 `VERSION`을 올리고 테스트한다. 정식 버전은 `X.Y.Z`, 사전 버전은 `X.Y.Z-rc.N`,
   `X.Y.Z-beta.N` 또는 `X.Y.Z-alpha.N` 형식이다.
3. 변경을 커밋하고 배포할 커밋에 `v`와 버전으로 구성한 태그를 붙여 GitHub에 푸시한다.
   예를 들어 `VERSION`이 `0.2.0`이면 태그는 `v0.2.0`이다.

`.github/workflows/release.yml`은 Windows와 Ubuntu에서 테스트한 뒤 버전과 태그 일치 여부를 검증한다.
통과하면 ZIP과 SHA256SUMS를 첨부해 릴리스를 발행하고 변경 불가 상태를 확인한다.
사전 버전은 GitHub의 최신 정식 릴리스로 표시하지 않는다.

아래 명령은 로컬 테스트와 패키징만 수행한다.

```sh
python -I -m unittest discover -s tests -v
python -I tools/package.py --repository Minusi/DAI --tag v0.2.0
```

공통 코드와 정책은 `kit/.harness/`에 있다. 테스트는 임시 Git 저장소와 모의 GitHub 응답을 사용한다.
실제 에이전트의 훅 호출과 GitHub의 배포 결과는 별도로 확인한다.
