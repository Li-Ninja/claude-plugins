# claude-plugins

給團隊使用的 Claude Code plugin marketplace（marketplace 名稱 `ninja-plugins`，安裝時寫在 `@` 後面）。一個 repo 放多個 plugin，各自獨立版本與說明。

## 加入 marketplace

在 Claude Code 輸入：

```text
/plugin marketplace add https://github.com/Li-Ninja/claude-plugins.git
```

之後用 `/plugin install <plugin>@ninja-plugins` 安裝需要的 plugin；更新用 `/plugin marketplace update ninja-plugins`。

## Plugins

| Plugin | 說明 | 文件 |
| --- | --- | --- |
| `team` | `/team` 大項目分流：主 session 當大腦，拆工作線、每線一個子 session 在獨立 worktree 實作，整合回一條整合分支。只用 Claude，需桌面版 | [plugins/team/README.md](plugins/team/README.md) |

## 新增 plugin

1. 建 `plugins/<name>/`，放 `.claude-plugin/plugin.json` 與 skills / hooks / scripts 等元件，以及自己的 `README.md`。
2. 在 `.claude-plugin/marketplace.json` 的 `plugins` 加一筆（`source: "./plugins/<name>"`，`version` 與 `plugin.json` 一致）。
3. 更新上表，跑 `claude plugin validate .` 與該 plugin 的測試。
