<p align="center"><img src= "https://github.com/1Panel-dev/maxkb/assets/52996290/c0694996-0eed-40d8-b369-322bf2a380bf" alt="MaxKB" width="300" /></p>
<h3 align="center">エンタープライズ向けエージェントを構築するためのオープンソースプラットフォーム</h3>
<p align="center"><a href="https://trendshift.io/repositories/9113" target="_blank"><img src="https://trendshift.io/api/badge/repositories/9113" alt="1Panel-dev%2FMaxKB | Trendshift" style="width: 250px; height: 55px;" width="250" height="55"/></a></p>
<p align="center">
  <a href="https://www.gnu.org/licenses/gpl-3.0.html#license-text"><img src="https://img.shields.io/github/license/1Panel-dev/maxkb?color=%231890FF" alt="License: GPL v3"></a>
  <a href="https://github.com/1Panel-dev/maxkb/releases/latest"><img src="https://img.shields.io/github/v/release/1Panel-dev/maxkb" alt="Latest release"></a>
  <a href="https://github.com/1Panel-dev/maxkb"><img src="https://img.shields.io/github/stars/1Panel-dev/maxkb?color=%231890FF&style=flat-square" alt="Stars"></a>
  <a href="https://hub.docker.com/r/1panel/maxkb"><img src="https://img.shields.io/docker/pulls/1panel/maxkb?label=downloads" alt="Download"></a><br/>
  [<a href="/README.md">日本語</a>] | [<a href="/README_EN.md">English</a>] | [<a href="/README_CN.md">中文(简体)</a>]
</p>
<hr/>

MaxKB = Max Knowledge Brain は、エンタープライズ向けエージェントを構築するためのオープンソースプラットフォームです。MaxKB は Retrieval-Augmented Generation（RAG）パイプラインを統合し、堅牢なワークフローをサポートし、高度な MCP ツール活用機能を提供します。MaxKB は、インテリジェントなカスタマーサービス、社内ナレッジベース、学術研究、教育など、幅広いシーンで活用されています。

- **マルチモーダルな知識基盤 — 回答をビジネスに即したものにする**
RAG（Retrieval-Augmented Generation）を活用し、MaxKB は企業の文書、画像、表を検索可能なプライベート知識資産に変換します。解析、チャンク分割、ベクトル化を自動化し、LLM のハルシネーションを効果的に抑制しながら、複雑なレイアウトの文書も正確に理解できるようにします。すべての回答をビジネスの実際のニーズに沿ったものに保ちます。

- **柔軟なオーケストレーション — インテリジェントな Q&A から業務自動化へ**
Workflow ノードとエージェント（Agent）オーケストレーションを中心に、MaxKB は繰り返し発生する手作業を実行可能な AI ワークフローに変換します。豊富な組み込みツールとノードにより、エージェントは「回答」するだけでなく、「業務を遂行」できます。

- **オープンポータル — 主要な AI オフィスエコシステムと一度の接続で統合**
エージェントポータルと標準化された MCP インターフェースを通じて、MaxKB はエージェントと知識の機能を外部に提供し、Skills エコシステムにシームレスに統合します。開発者はエンドユーザーの API Key を使って WorkBuddy、Qwen Office、Doubao Work などの AI オフィスエージェントに接続でき、MaxKB の知識と機能をユーザーが使い慣れた業務シーンでいつでも利用できます。

- **ノーコード埋め込み — あらゆる業務システムにインテリジェントな Q&A を**
既存のシステムを改修することなく、わずか数ステップでインテリジェントな Q&A 機能をサードパーティーの業務プラットフォームに埋め込めます。既存システムは追加コストなしでスマートなサービス体験を獲得でき、ユーザー満足度を継続的に向上させます。

## クイックスタート

以下のコマンドを実行して、Docker で MaxKB コンテナを起動します:

```bash
docker run -d --name=maxkb --restart=always -p 8080:8080 -v ~/.maxkb:/opt/maxkb 1panel/maxkb
```

`http://your_server_ip:8080` で MaxKB の Web インターフェースにアクセスできます。デフォルトの管理者アカウントは次のとおりです:

- ユーザー名: admin
- パスワード: MaxKB@123..

中国国内で Docker イメージの Pull に失敗する場合は、[オフラインインストール手順](https://maxkb.cn/docs/v2/installation/offline_installtion/) を参照してください。

## スクリーンショット

<table style="border-collapse: collapse; border: 1px solid black;">
  <tr>
    <td style="padding: 5px;background-color:#fff;"><img src= "https://github.com/user-attachments/assets/c5798528-7e50-4941-8b81-7a79e3483ea1" alt="MaxKB Demo1"   /></td>
    <td style="padding: 5px;background-color:#fff;"><img src= "https://github.com/user-attachments/assets/99b47be5-e558-425c-8dc5-9e9bb4d3ea9f" alt="MaxKB Demo2"   /></td>
  </tr>
  <tr>
    <td style="padding: 5px;background-color:#fff;"><img src= "https://github.com/user-attachments/assets/94cc3f5f-51f4-42c1-947f-506f4bfac6ef" alt="MaxKB Demo3"   /></td>
    <td style="padding: 5px;background-color:#fff;"><img src= "https://github.com/user-attachments/assets/4e98fc92-e365-4445-b46b-9b321701e01b" alt="MaxKB Demo4"   /></td>
  </tr>
</table>

## 技術スタック

- フロントエンド：[Vue.js](https://vuejs.org/)
- バックエンド：[Python / Django](https://www.djangoproject.com/)
- LLM フレームワーク：[LangChain](https://www.langchain.com/)
- データベース：[PostgreSQL + pgvector](https://www.postgresql.org/)

## ライセンス

本ソフトウェアは GNU General Public License version 3（GPLv3）（以下「本ライセンス」）に基づいてライセンスされています。本ライセンスに従わない限り、本ソフトウェアを使用することはできません。本ライセンスの全文は以下から入手できます:

<https://www.gnu.org/licenses/gpl-3.0.html>

適用法令で求められる場合を除き、本ソフトウェアは「現状のまま（AS IS）」で提供され、明示または黙示を問わず、いかなる保証も行われません。詳細は本ライセンスを参照してください。
