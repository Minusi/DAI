"""Load optional project guidance without following links or executing files."""


def load(root, config):
    options = config.get("policies", {})
    if not isinstance(options, dict) or type(options.get("enabled", True)) is not bool:
        return {}, ["Expected boolean policies.enabled in project settings"]
    if not options.get("enabled", True):
        return {}, []
    folder = root / ".dai/policies"
    documents, warnings = {}, []
    try:
        if folder.is_symlink() or folder.resolve() != folder:
            return {}, ["Refusing linked directory .dai/policies"]
        if not folder.exists():
            return {}, []
        files = sorted(folder.iterdir(), key=lambda p: p.name)
    except (OSError, RuntimeError):
        return {}, ["Cannot read .dai/policies"]
    for file in files:
        if file.name.startswith(".") or file.suffix.lower() != ".md":
            continue
        name = file.relative_to(root).as_posix()
        try:
            if file.is_symlink() or not file.is_file() or file.resolve() != file:
                warnings.append(f"Expected a regular policy file: {name}")
                continue
            text = file.read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeError, RuntimeError):
            warnings.append(f"Cannot read UTF-8 policy: {name}")
            continue
        if text:
            documents[name] = text
    return documents, warnings


def context(root, config):
    documents, warnings = load(root, config)
    parts = [f"[DAI WARN] {warning}" for warning in warnings]
    if documents:
        parts.append("프로젝트 작업 지침을 적용한다. 사용자 요청과 DAI의 커밋·검증 보호 규칙을 우선한다.")
        parts.extend(f"### {name}\n{text}" for name, text in documents.items())
    return "".join("\n\n" + part for part in parts)
