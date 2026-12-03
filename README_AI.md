# mmlabc のリリースと開発

## BRAT 向けのリリース

Python 3.11 以降、Git、Node.js 18.20 以降と npm を使います。[動作確認用 Vault の初期設定](#動作確認用-vault-の初期設定)を済ませ、mmlabc を有効にした Vault を Obsidian で開きます。コマンドはリポジトリのルートで実行します。

1. **dry-run を実行する。**

   ```text
   python scripts/build.py
   ```

   チェックアウト済みのプラグインソースに上流の変換器 2 種を組み込み、`package-lock.json` の依存関係でビルドします。変換テストを行い、候補を Vault に配置して再読み込みします。既定のバージョンは `manifest.json` の次のパッチ版です。指定する場合は `python scripts/build.py --version 0.0.7` のように実行します。

2. **結果を確認する。** ログで変換結果の差分、再読み込み後の `loaded: true`、エラーや警告を確認し、譜面表示とクリック再生を試します。dry-run が表示した `.upstream/` 配下の候補ディレクトリには、配布物と、変換器のコミット SHA およびプラグインの取り込み元を記録した `candidate.json` があります。同じバージョンでやり直すと、候補は別のディレクトリに保存されます。

3. **確認した候補を公開する。** dry-run の末尾に表示されたコマンドを使います。公開を始めるには、未追跡ファイルも含め作業ツリーに変更がないこと、ローカルの `main` と `origin/main` が同期していること、GitHub CLI（`gh`）で公開先への書き込み権限があることが必要です。

   ```text
   python scripts/build.py release <候補ディレクトリ名>
   ```

   `release` は候補の成果物と変換器を取り込み、`manifest.json` のバージョンと `versions.json` の対応表を同じコミットで更新します。コミットした `main` とバージョンタグを push し、`main.js`、`manifest.json`、`styles.css`、ビルド元の `source.zip` を GitHub のドラフトとしてアップロードします。検証が通れば公開します。途中で失敗した場合は、原因を解消してから同じ候補で再実行できます。[BRAT の開発者ガイド](https://github.com/TfTHacker/obsidian42-brat/blob/main/BRAT-DEVELOPER-GUIDE.md#how-to-prepare-your-plugin-for-brat)

公開後はリリースタグのチェックアウト、または展開した `source.zip` で `npm ci` と `npm run build` を実行すると、公開時と同じソース・依存関係から `main.js` を再生成できます。

AI が `release` を実行するには、コミットと push の明示指示が必要です。

## 動作確認用 Vault の初期設定

1. Vault の `.obsidian/plugins/music-code-blocks-mmlabc/` がなければ作成し、Git 管理外の `secrets/build.toml` にその絶対パスを書きます。

   ```toml
   plugin_dir = "X:/Obsidian Vault/.obsidian/plugins/music-code-blocks-mmlabc"
   ```

2. 初回の配置には [`deploy-local`](#deploy-local) を使えます。配置後、Obsidian のコミュニティプラグイン設定で mmlabc を有効にします。
3. Obsidian インストーラー 1.12.7 以降を使い、設定の「一般」でコマンドラインインターフェースを有効にして CLI を登録します。[Obsidian CLI の公式ヘルプ](https://obsidian.md/help/cli#install-obsidian-cli)

BRAT の更新や再インストールで候補が上書きされる場合があるため、mmlabc を BRAT の追跡対象にしていない Vault を使います。

## サブコマンド

### `prepare` と `check-vault`

Vault を開けないときは `prepare` で候補を作成できます。バージョンを指定する場合は `prepare 0.0.7` のように指定します。

```text
python scripts/build.py prepare
python scripts/build.py check-vault <候補ディレクトリ名>
```

`check-vault` は保存済みの候補を Vault に配置し、再読み込みと診断を行います。`prepare` の後や、dry-run で候補を保存した後に Vault の確認に失敗したときに使います。`check-vault` と dry-run では、Vault の名前・ID を `--vault`、CLI の実行ファイルを `--cli` で指定できます。

上流プラグインを直接 clone する旧手順で作った候補は、`prepare` または dry-run で作り直します。

### `deploy-local`

編集中のソースとチェックアウト済みの変換器を使います。公開候補と同じ `npm ci` と `npm run build` でビルドして Vault に配置します。

```text
python scripts/build.py deploy-local
```

`npm run build` が成功すると `main.js`、`manifest.json`、`styles.css` を配置します。生成される `main.js` は Git の管理対象です。配置後は [`diagnose`](#diagnose) の `--reload-mml` で再読み込みし、`mml` の `cde` と `chord` の `C F` で五線譜の表示とクリック再生を確認します。

### `diagnose`

調べる Vault を Obsidian で開き、`<Vault名またはID>` を実際の値に置き換えて実行します。

```text
python scripts/build.py diagnose --vault "<Vault名またはID>"
python scripts/build.py diagnose --vault "<Vault名またはID>" --reload-mml
python scripts/build.py diagnose --vault "<Vault名またはID>" --watch 30
```

- mmlabc と BRAT の有効設定・ロード状態、および採取済みの JavaScript エラーを表示します。
- `--reload-mml` は mmlabc を再読み込みします。
- `--watch 30` は採取を開始してから 30 秒待ちます。その間に、譜面をクリックするか、BRAT で問題が出た操作を再現してください。
- `--reload-mml` と `--watch` は、再読み込みまたは待機の後にコンソールエラーと警告を各最大 30 件取得します。既に採取されていたログも含まれる場合があります。

### `build-upstream`

Obsidian ABC.JS plugin の完全なコミット SHA と、Git 管理外の `.upstream/` 内で使う新しいディレクトリ名を指定します。以下は上流の 1.6.4 を使う例です。

```text
python scripts/build.py build-upstream 646eb598df37507c2f7919609b3a30690c651e3d mmlabc-upstream-1.6.4
```

上流の更新を取り込む前に試すためのコマンドです。上流を clone し、MML・コード進行の登録処理と変換器を追加して、上流の依存関係でビルドします。manifest には mmlabc の ID とバージョンなどを設定し、必要な Obsidian バージョンは上流の設定を使います。取り込む変更はこのリポジトリのソースと依存関係に反映してから、`prepare` で公開候補を作ります。

ビルド成功後、clone を `.upstream/<ディレクトリ名>/` に保存し、そこから `main.js`、`manifest.json`、`styles.css` を `secrets/build.toml` の `plugin_dir` に配置します。[`diagnose`](#diagnose) の `--reload-mml` で再読み込みできます。ビルドだけ行う場合は `--no-deploy` を付けます。この場合は配置先の設定も不要です。

出力先で `git diff HEAD` と `git status --short` を実行すると、適用した変更と追加ファイルを確認できます。確認が済んだ候補は削除できます。

パッチが競合した場合は Git が対象ファイルを出力し、スクリプトはビルド前に終了します。取り込み先のコードに合わせて `patches/obsidian-abcjs-main.patch` を更新してから再実行します。

### `review-converter`

`npm ci` 済みのリポジトリで、ライブラリ名と候補の完全なコミット SHA を指定します。以下は取り込み時のコミットを使う例です。

```text
python scripts/build.py review-converter mml2abc 72f765a5c94491878dc6eb559b1613f48eada8cf
python scripts/build.py review-converter chord2mml e0d7e148abff482e40ae4f0c87d2a1b0a7d47527
```

一時ディレクトリに上流を clone し、そのコミットの `dist` にあるファイルを現在の版と比較します。`--diff` を付けると差分の全文も表示します。

候補のファイルだけ差し替えた組み合わせを一時ディレクトリ内で Node.js で実行し、`cde`、`C F`、`V7 I` を ABC に変換します。解析にはこのリポジトリにインストール済みの abcjs を使います。ABC の内容が変わった場合は両方を出力し、変換や解析の失敗は終了コードで知らせます。

## 取り込み時の参照コミット

- 現在のプラグインソースと esbuild 設定の取り込み元。[上流の `646eb59`](https://github.com/abcjs-music/obsidian-plugin-abcjs/commit/646eb598df37507c2f7919609b3a30690c651e3d)
- Obsidian ABC.JS plugin の初回コピーとの比較基準。[上流の `96ea3b5`](https://github.com/abcjs-music/obsidian-plugin-abcjs/commit/96ea3b5f365f9522ffe18b8dd4ceff4e7ec3ec07)
- `mml/mml2abc.mjs` の取り込み元は上流の `dist/mml2abc.mjs` です。[mml2abc の `72f765a`](https://github.com/cat2151/mml2abc/commit/72f765a5c94491878dc6eb559b1613f48eada8cf)
- `mml/chord2mml.js` の取り込み元は上流の `dist/chord2mml.js` です。[chord2mml の `e0d7e14`](https://github.com/cat2151/chord2mml/commit/e0d7e148abff482e40ae4f0c87d2a1b0a7d47527)
