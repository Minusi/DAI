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

업데이트할 때는 처음과 같은 옵션으로 설치기를 실행한다. 관리 파일을 직접 수정했다면 충돌을 먼저 해결한다.
기존 프로젝트 설정, 다른 도구의 훅과 Git 속성은 유지한다. 선택하지 않은 에이전트 파일은 삭제하지 않는다.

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

## 개발

공통 코드와 정책은 `kit/.harness/`에서 관리한다. 설치본이 DAI 원본 경로에 의존하지 않으므로 수정 후 다시 설치한다.
`python -I tests/test_commit.py`로 임시 저장소에서 설치와 커밋, 세션 격리, 에이전트 이벤트 처리를 검증한다.
실제 에이전트가 훅을 호출하는지는 별도로 확인한다.
