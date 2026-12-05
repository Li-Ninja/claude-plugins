# claude-plugins

給團隊使用的 Claude Code plugin marketplace（marketplace 名稱 `ninja-plugins`，安裝時寫在 `@` 後面）。目前所有 skill 都放在同一個 plugin `ninja`，裝一次就全部取得。

## 加入 marketplace

在 Claude Code 輸入：

```text
/plugin marketplace add https://github.com/Li-Ninja/claude-plugins.git
```

之後用 `/plugin install ninja@ninja-plugins` 安裝；更新用 `/plugin marketplace update ninja-plugins`。

## Plugins

| Plugin | 說明 | 文件 |
| --- | --- | --- |
| `ninja` | 工具組，一次安裝取得所有 skill。目前有 `/team`（大項目分流：大腦 + 子 session + 整合分支，只用 Claude，需桌面版） | [plugins/ninja/README.md](plugins/ninja/README.md) |

## 新增 skill

1. 在 `plugins/ninja/skills/<name>/SKILL.md` 新增 skill；需要的 script 放 `plugins/ninja/scripts/`，測試放 `plugins/ninja/tests/`。
2. 若要加 hook，寫進 `plugins/ninja/hooks/hooks.json`，且必須只對用到該 skill 的 session 生效（所有裝了 `ninja` 的人都會載入）。
3. 更新 `plugins/ninja/README.md` 的 skill 表與上表；`plugin.json` 與 `marketplace.json` 的 `version` 一起升。
4. 跑 `claude plugin validate .`、`claude plugin validate plugins/ninja` 與測試。
