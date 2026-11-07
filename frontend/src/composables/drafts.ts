/** 本地草稿：键包含用户/题目/语言/上下文，隔离不同身份与语言（方案 §3.3）。 */

export interface DraftKey {
  userId: string | null
  problemId: string
  language: string
  context: string
}

const DRAFT_VERSION = 'v1'

export function draftStorageKey(key: DraftKey): string {
  const user = key.userId ?? 'anon'
  return `oj:draft:${DRAFT_VERSION}:${user}:${key.problemId}:${key.language}:${key.context}`
}

export function loadDraft(key: DraftKey): string | null {
  try {
    return localStorage.getItem(draftStorageKey(key))
  } catch {
    return null
  }
}

export function saveDraft(key: DraftKey, source: string): void {
  try {
    localStorage.setItem(draftStorageKey(key), source)
  } catch {
    // 配额/隐私模式失败：忽略，不阻断编辑
  }
}

export function clearDraft(key: DraftKey): void {
  try {
    localStorage.removeItem(draftStorageKey(key))
  } catch {
    // 忽略
  }
}

const LANGUAGE_PREF = 'oj:pref:language'

export function loadPreferredLanguage(userId: string | null): string | null {
  try {
    return localStorage.getItem(`${LANGUAGE_PREF}:${userId ?? 'anon'}`)
  } catch {
    return null
  }
}

export function savePreferredLanguage(userId: string | null, language: string): void {
  try {
    localStorage.setItem(`${LANGUAGE_PREF}:${userId ?? 'anon'}`, language)
  } catch {
    // 忽略
  }
}

export const LANGUAGE_TEMPLATES: Record<string, string> = {
  cpp17: `#include <iostream>
using namespace std;

int main() {
    int a, b;
    cin >> a >> b;
    cout << a + b << endl;
    return 0;
}
`,
  python3: `import sys

def main() -> None:
    data = sys.stdin.read().split()
    if data:
        a, b = int(data[0]), int(data[1])
        print(a + b)

if __name__ == "__main__":
    main()
`,
}
