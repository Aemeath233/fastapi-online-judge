/** 本地草稿：键包含用户/题目/语言/上下文，隔离不同身份与语言（方案 §3.3）。 */

export interface DraftKey {
  userId: string | null
  problemId: string
  language: string
  context: string
}

const DRAFT_VERSION = 'v1'
const EDITED_AT = 'oj:draft-edited:'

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
    const storageKey = draftStorageKey(key)
    if (localStorage.getItem(storageKey) === source) return
    localStorage.setItem(storageKey, source)
    if (key.userId && key.context === 'practice' && hasUserSource(key.language, source)) {
      localStorage.setItem(EDITED_AT + storageKey, String(Date.now()))
    } else {
      localStorage.removeItem(EDITED_AT + storageKey)
    }
  } catch {
    // 配额/隐私模式失败：忽略，不阻断编辑
  }
}

export function clearDraft(key: DraftKey): void {
  try {
    const storageKey = draftStorageKey(key)
    localStorage.removeItem(storageKey)
    localStorage.removeItem(EDITED_AT + storageKey)
  } catch {
    // 忽略
  }
}

export interface RecentDraft {
  slug: string
  language: string
  editedAt: number
}

function hasUserSource(language: string, source: string | null): boolean {
  return !!source?.trim() && source !== LANGUAGE_TEMPLATES[language]
}

export function recentPracticeDrafts(userId: string): RecentDraft[] {
  const prefix = `oj:draft:${DRAFT_VERSION}:${userId}:`
  const drafts = new Map<string, RecentDraft>()
  try {
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i)
      if (!key?.startsWith(prefix)) continue
      const [slug, language, context] = key.slice(prefix.length).split(':')
      if (!slug || !language || context !== 'practice' || !/^[a-z0-9][a-z0-9-]{0,63}$/.test(slug)) continue
      if (!hasUserSource(language, localStorage.getItem(key))) continue
      const editedAt = Number(localStorage.getItem(EDITED_AT + key)) || 0
      const previous = drafts.get(slug)
      if (!previous || editedAt > previous.editedAt) {
        drafts.set(slug, { slug, language, editedAt })
      }
    }
  } catch {
    // 隐私模式可能不允许读浏览器存储。
  }
  return [...drafts.values()].sort((a, b) => b.editedAt - a.editedAt).slice(0, 20)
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
  java21: `import java.util.Scanner;

public class Main {
    public static void main(String[] args) {
        Scanner input = new Scanner(System.in);
        int a = input.nextInt();
        int b = input.nextInt();
        System.out.println(a + b);
    }
}
`,
}
