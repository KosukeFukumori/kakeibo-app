<template>
  <div class="ai-settings-section">
    <h3 class="section-title">AI設定（OpenAI）</h3>

    <div v-if="loading" class="loading-text">読み込み中...</div>

    <template v-else>
      <!-- ───────── セクション1: LLMベース設定 ───────── -->
      <div class="subsection">
        <h4 class="subsection-title">LLMベース設定</h4>

        <div class="setting-row">
          <label class="setting-label">プロバイダ</label>
          <select v-model="llmProvider" class="setting-input">
            <option value="openai">OpenAI互換API</option>
            <option value="vertex">Vertex AI（サービスアカウント）</option>
          </select>
        </div>

        <template v-if="llmProvider === 'openai'">
          <div class="setting-row">
            <label class="setting-label">APIキー</label>
            <div class="input-group">
              <input
                v-model="apiKey"
                :type="showKey ? 'text' : 'password'"
                class="setting-input"
                :placeholder="apiKeySet ? '設定済み（変更する場合のみ入力）' : 'APIキーを入力'"
              />
              <button class="toggle-btn" @click="showKey = !showKey">
                {{ showKey ? '隠す' : '表示' }}
              </button>
            </div>
          </div>

          <div class="setting-row">
            <label class="setting-label">ベースURL（任意）</label>
            <input
              v-model="baseUrl"
              type="text"
              class="setting-input"
              placeholder="空欄でOpenAI公式API"
            />
            <span class="setting-hint">Azure の場合: https://リソース名.openai.azure.com</span>
          </div>

          <div class="setting-row">
            <label class="setting-label">APIバージョン（Azure用）</label>
            <input
              v-model="apiVersion"
              type="text"
              class="setting-input"
              placeholder="空欄でOpenAI公式API（例: 2025-03-01-preview）"
            />
          </div>
        </template>

        <template v-else>
          <div class="setting-row">
            <label class="setting-label">プロジェクトID</label>
            <input
              v-model="vertexProjectId"
              type="text"
              class="setting-input"
              placeholder="my-gcp-project"
            />
          </div>

          <div class="setting-row">
            <label class="setting-label">リージョン</label>
            <input
              v-model="vertexLocation"
              type="text"
              class="setting-input"
              placeholder="us-central1"
            />
          </div>

          <div class="setting-row">
            <label class="setting-label">サービスアカウントJSON</label>
            <textarea
              v-model="vertexServiceAccountJson"
              class="setting-textarea"
              rows="6"
              :placeholder="vertexSaJsonSet ? '設定済み（変更する場合のみ入力）' : 'サービスアカウントキーのJSONを貼り付け'"
            ></textarea>
            <span class="setting-hint">Vertex AI User ロールを持つサービスアカウントの鍵を貼り付けてください</span>
          </div>
        </template>

        <div class="action-row">
          <button class="save-btn" :disabled="savingBase" @click="handleSaveBase">
            {{ savingBase ? '保存中...' : '保存' }}
          </button>
          <span v-if="savedBase" class="saved-msg">保存しました</span>
          <span v-if="errorBase" class="error-msg">{{ errorBase }}</span>
        </div>
      </div>

      <!-- ───────── セクション2: Embedding設定 ───────── -->
      <div class="subsection">
        <h4 class="subsection-title">Embedding設定</h4>
        <p class="subsection-desc">カテゴリサジェストや意味検索で使用するベクトル埋め込みの設定です</p>

        <div class="setting-row">
          <label class="setting-label">Embeddingモデル</label>
          <input
            v-model="embeddingModel"
            type="text"
            class="setting-input"
            :placeholder="llmProvider === 'vertex' ? 'gemini-embedding-001' : 'text-embedding-3-small'"
          />
          <span v-if="llmProvider === 'vertex'" class="setting-hint">Vertex AI の場合、プロバイダ名（google/）を付けても付けなくても動作します（例: gemini-embedding-001）。OpenAIと次元数が異なるため切替後は再構築が必要です</span>
        </div>

        <div class="action-row">
          <button class="save-btn" :disabled="savingEmbedding" @click="handleSaveEmbedding">
            {{ savingEmbedding ? '保存中...' : '保存' }}
          </button>
          <span v-if="savedEmbedding" class="saved-msg">保存しました</span>
          <span v-if="errorEmbedding" class="error-msg">{{ errorEmbedding }}</span>
        </div>

        <!-- 取引名 -->
        <div class="sub-group" style="margin-top: 1rem;">
          <h5 class="sub-group-title">取引名</h5>
          <p class="setting-hint" style="margin-bottom: 0.5rem;">各取引の内容をベクトル化し、カテゴリ・支払方法の自動推測に使用します</p>
          <div class="action-row">
            <button
              v-if="!rebuilding"
              class="rebuild-btn"
              :disabled="!accountStore.currentAccountId"
              @click="handleRebuildEmbeddings"
            >
              再構築
            </button>
            <button
              v-if="rebuilding"
              class="stop-btn"
              @click="handleStopRebuild"
            >
              停止
            </button>
            <span v-if="rebuilding && rebuildTotal === 0" class="progress-msg">開始中...</span>
            <span v-if="rebuilding && rebuildTotal > 0" class="progress-msg">
              {{ rebuildCurrent }} / {{ rebuildTotal }} 件処理中
              <span v-if="rebuildErrors > 0" class="error-count">（エラー: {{ rebuildErrors }} 件）</span>
            </span>
            <span v-if="rebuildDone" class="saved-msg">
              {{ rebuildCurrent }} / {{ rebuildTotal }} 件完了
              <span v-if="rebuildErrors > 0" class="error-count">（エラー: {{ rebuildErrors }} 件）</span>
            </span>
          </div>
        </div>

        <!-- 商品名 -->
        <div class="sub-group">
          <h5 class="sub-group-title">商品名</h5>
          <p class="setting-hint" style="margin-bottom: 0.5rem;">ユニークな商品名をベクトル化し、表記揺れに対応した検索に使用します</p>
          <div class="action-row">
            <button
              v-if="!descRebuilding"
              class="rebuild-btn"
              :disabled="!accountStore.currentAccountId"
              @click="handleRebuildDescEmbeddings"
            >
              再構築
            </button>
            <button
              v-if="descRebuilding"
              class="stop-btn"
              @click="handleStopDescRebuild"
            >
              停止
            </button>
            <span v-if="descRebuilding && descRebuildTotal === 0" class="progress-msg">開始中...</span>
            <span v-if="descRebuilding && descRebuildTotal > 0" class="progress-msg">
              {{ descRebuildCurrent }} / {{ descRebuildTotal }} 件処理中
              <span v-if="descRebuildErrors > 0" class="error-count">（エラー: {{ descRebuildErrors }} 件）</span>
            </span>
            <span v-if="descRebuildDone" class="saved-msg">
              {{ descRebuildCurrent }} / {{ descRebuildTotal }} 件完了
              <span v-if="descRebuildErrors > 0" class="error-count">（エラー: {{ descRebuildErrors }} 件）</span>
            </span>
          </div>
        </div>
      </div>

      <!-- ───────── セクション3: カード明細解析（PDF取り込み） ───────── -->
      <div class="subsection">
        <h4 class="subsection-title">カード明細解析（PDF取り込み）</h4>

        <div class="setting-row">
          <label class="setting-label">モデル / デプロイ名</label>
          <input
            v-model="model"
            type="text"
            class="setting-input"
            :placeholder="llmProvider === 'vertex' ? 'gemini-3-flash-preview' : 'gpt-4o-mini'"
          />
          <span v-if="llmProvider === 'vertex'" class="setting-hint">Vertex AI の場合、プロバイダ名（google/）を付けても付けなくても動作します（例: gemini-3-flash-preview）</span>
        </div>

        <div class="setting-row">
          <div class="prompt-header">
            <label class="setting-label">明細パーサーのプロンプト</label>
            <button class="reset-btn" @click="handleResetPrompt">デフォルトに戻す</button>
          </div>
          <textarea
            v-model="aiParsePrompt"
            class="setting-textarea"
            rows="12"
            placeholder="空欄の場合はデフォルトのプロンプトが使用されます"
          />
          <span class="setting-hint">AI明細パーサーが使用するシステムプロンプトをカスタマイズできます</span>
        </div>

        <div class="action-row">
          <button class="save-btn" :disabled="savingParse" @click="handleSaveParse">
            {{ savingParse ? '保存中...' : '保存' }}
          </button>
          <span v-if="savedParse" class="saved-msg">保存しました</span>
          <span v-if="errorParse" class="error-msg">{{ errorParse }}</span>
        </div>
      </div>

      <!-- ───────── セクション3: カテゴリサジェスチョン ───────── -->
      <div class="subsection">
        <h4 class="subsection-title">カテゴリサジェスチョン</h4>
        <p class="subsection-desc">取引入力時にカテゴリ・支払方法を自動で候補表示します。まずDBの取引履歴から完全一致で検索し、見つからない場合に以下のフォールバックを順に試行します</p>

        <div class="setting-row">
          <label class="toggle-row">
            <span class="setting-label">サジェスト機能</span>
            <button
              class="toggle-switch"
              :class="{ active: suggestEnabled }"
              role="switch"
              :aria-checked="suggestEnabled"
              @click="suggestEnabled = !suggestEnabled"
            >
              <span class="toggle-thumb" />
            </button>
            <span class="toggle-label">{{ suggestEnabled ? '有効' : '無効' }}</span>
          </label>
        </div>

        <template v-if="suggestEnabled">
          <!-- Embedding フォールバック サブセクション -->
          <div class="sub-group">
            <div class="setting-row">
              <label class="toggle-row">
                <span class="setting-label">Embedding フォールバック</span>
                <button
                  class="toggle-switch"
                  :class="{ active: suggestEmbeddingEnabled }"
                  role="switch"
                  :aria-checked="suggestEmbeddingEnabled"
                  @click="suggestEmbeddingEnabled = !suggestEmbeddingEnabled"
                >
                  <span class="toggle-thumb" />
                </button>
                <span class="toggle-label">{{ suggestEmbeddingEnabled ? '有効' : '無効' }}</span>
              </label>
              <span class="setting-hint">DB検索で見つからない場合、過去の取引をベクトル類似度で検索し推測します</span>
            </div>

            <template v-if="suggestEmbeddingEnabled">
              <div class="setting-row">
                <label class="setting-label">類似判定の厳しさ</label>
                <input
                  v-model="distanceThreshold"
                  type="text"
                  class="setting-input"
                  placeholder="0.95"
                />
                <span class="setting-hint">1.0 に近いほど厳密（似た取引のみ採用）、低いほど緩く多くヒット。空欄の場合は 0.95</span>
              </div>
            </template>
          </div>

          <!-- LLM フォールバック サブセクション -->
          <div class="sub-group">
            <div class="setting-row">
              <label class="toggle-row">
                <span class="setting-label">LLM フォールバック</span>
                <button
                  class="toggle-switch"
                  :class="{ active: suggestLlmEnabled }"
                  role="switch"
                  :aria-checked="suggestLlmEnabled"
                  @click="suggestLlmEnabled = !suggestLlmEnabled"
                >
                  <span class="toggle-thumb" />
                </button>
                <span class="toggle-label">{{ suggestLlmEnabled ? '有効' : '無効' }}</span>
              </label>
              <span class="setting-hint">Embedding でも候補が見つからない場合に LLM で推測します</span>
            </div>

            <template v-if="suggestLlmEnabled">
              <div class="setting-row">
                <label class="setting-label">LLMモデル（フォールバック用）</label>
                <input
                  v-model="suggestLlmModel"
                  type="text"
                  class="setting-input"
                  placeholder="空欄の場合「明細解析」のモデルを使用"
                />
                <span class="setting-hint">Embeddingで判定できない場合に使用するモデル<template v-if="llmProvider === 'vertex'">（Vertex AI の場合、プロバイダ名 google/ を付けても付けなくても動作します）</template></span>
              </div>

              <div class="setting-row">
                <div class="prompt-header">
                  <label class="setting-label">LLMプロンプト</label>
                  <button class="reset-btn" @click="handleResetSuggestPrompt">デフォルトに戻す</button>
                </div>
                <textarea
                  v-model="suggestLlmPrompt"
                  class="setting-textarea"
                  rows="5"
                  placeholder="空欄の場合はデフォルトのプロンプトが使用されます"
                />
                <span class="setting-hint">カテゴリ推測LLMへの指示文。カテゴリ一覧・支払方法一覧・取引情報は自動で追記されます</span>
              </div>
            </template>
          </div>
        </template>

        <div class="action-row">
          <button class="save-btn" :disabled="savingSuggest" @click="handleSaveSuggest">
            {{ savingSuggest ? '保存中...' : '保存' }}
          </button>
          <span v-if="savedSuggest" class="saved-msg">保存しました</span>
          <span v-if="errorSuggest" class="error-msg">{{ errorSuggest }}</span>
        </div>
      </div>

      <!-- ───────── セクション5: レシート読み取り ───────── -->
      <div class="subsection">
        <h4 class="subsection-title">レシート読み取り</h4>
        <p class="subsection-desc">レシート写真から品目・金額を読み取る（OCR）機能と、取引登録前に店名・日付・合計を自動入力するスキャン機能の設定です</p>

        <div class="setting-row">
          <label class="setting-label">モデル（任意）</label>
          <input
            v-model="receiptModel"
            type="text"
            class="setting-input"
            placeholder="空欄の場合「カード明細解析」のモデルを使用"
          />
          <span class="setting-hint">レシート読み取り専用のモデル。空欄ならカード明細解析と同じモデルを使用します<template v-if="llmProvider === 'vertex'">（Vertex AI の場合、プロバイダ名 google/ を付けても付けなくても動作します）</template></span>
        </div>

        <div class="setting-row">
          <div class="prompt-header">
            <label class="setting-label">レシートOCRプロンプト</label>
            <button class="reset-btn" @click="handleResetReceiptPrompt">デフォルトに戻す</button>
          </div>
          <textarea
            v-model="receiptPrompt"
            class="setting-textarea"
            rows="8"
            placeholder="空欄の場合はデフォルトのプロンプトが使用されます"
          />
          <span class="setting-hint">取引登録後にレシート写真を添付した際、品目・金額を読み取るプロンプト</span>
        </div>

        <div class="setting-row">
          <div class="prompt-header">
            <label class="setting-label">レシートスキャンプロンプト（取引登録前）</label>
            <button class="reset-btn" @click="handleResetReceiptScanPrompt">デフォルトに戻す</button>
          </div>
          <textarea
            v-model="receiptScanPrompt"
            class="setting-textarea"
            rows="8"
            placeholder="空欄の場合はデフォルトのプロンプトが使用されます"
          />
          <span class="setting-hint">店名・日付・合計のみを素早く抽出するプロンプト。明細行の抽出は不要です</span>
        </div>

        <div class="action-row">
          <button class="save-btn" :disabled="savingReceipt" @click="handleSaveReceipt">
            {{ savingReceipt ? '保存中...' : '保存' }}
          </button>
          <span v-if="savedReceipt" class="saved-msg">保存しました</span>
          <span v-if="errorReceipt" class="error-msg">{{ errorReceipt }}</span>
        </div>
      </div>

      <!-- ───────── セクション6: 商品名検索 ───────── -->
      <div class="subsection">
        <h4 class="subsection-title">商品名検索</h4>
        <p class="subsection-desc">レシート明細一覧の検索で使用するベクトル類似度のしきい値を設定します</p>

        <div class="setting-row">
          <label class="setting-label">類似度しきい値</label>
          <input
            v-model="descSearchThreshold"
            type="text"
            class="setting-input"
            placeholder="0.70"
          />
          <span class="setting-hint">1.0 に近いほど厳密（完全一致に近い結果のみ）、低いほど緩く多くヒット。空欄の場合は 0.70</span>
        </div>

        <div class="action-row">
          <button class="save-btn" :disabled="savingEmbedding" @click="handleSaveDescSearch">
            {{ savingEmbedding ? '保存中...' : '保存' }}
          </button>
          <span v-if="savedDescSearch" class="saved-msg">保存しました</span>
          <span v-if="errorDescSearch" class="error-msg">{{ errorDescSearch }}</span>
        </div>
      </div>

    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { getAppSettings, getDefaultPrompt, getDefaultReceiptPrompt, getDefaultReceiptScanPrompt, getDefaultSuggestPrompt, startRebuildDescriptionEmbeddings, startRebuildEmbeddings, stopRebuildDescriptionEmbeddings, stopRebuildEmbeddings, streamDescRebuildProgress, streamRebuildProgress, updateAppSetting } from '@/api/appSettings'
import { useAccountStore } from '@/stores/account'

const accountStore = useAccountStore()
const loading = ref(true)
const showKey = ref(false)

// セクション1: LLMベース設定
const llmProvider = ref<'openai' | 'vertex'>('openai')
const apiKey = ref('')
const apiKeySet = ref(false)
const baseUrl = ref('')
const apiVersion = ref('')
const vertexProjectId = ref('')
const vertexLocation = ref('')
const vertexServiceAccountJson = ref('')
const vertexSaJsonSet = ref(false)
const savingBase = ref(false)
const savedBase = ref(false)
const errorBase = ref('')

// セクション2: 明細解析
const model = ref('')
const aiParsePrompt = ref('')
const savingParse = ref(false)
const savedParse = ref(false)
const errorParse = ref('')

// セクション3: カテゴリサジェスチョン
const suggestEnabled = ref(true)
const suggestEmbeddingEnabled = ref(true)
const suggestLlmEnabled = ref(true)
const suggestLlmModel = ref('')
const suggestLlmPrompt = ref('')
const distanceThreshold = ref('')
const savingSuggest = ref(false)
const savedSuggest = ref(false)
const errorSuggest = ref('')

// セクション4: Embedding設定
const embeddingModel = ref('')
const savingEmbedding = ref(false)
const savedEmbedding = ref(false)
const errorEmbedding = ref('')
const rebuilding = ref(false)
const rebuildCurrent = ref(0)
const rebuildTotal = ref(0)
const rebuildErrors = ref(0)
const rebuildDone = ref(false)
const abortRef = ref<AbortController | null>(null)
// 商品名 Embedding
const descRebuilding = ref(false)
const descRebuildCurrent = ref(0)
const descRebuildTotal = ref(0)
const descRebuildErrors = ref(0)
const descRebuildDone = ref(false)
const descAbortRef = ref<AbortController | null>(null)
const descSearchThreshold = ref('')

// セクション4: レシート読み取り
const receiptModel = ref('')
const receiptPrompt = ref('')
const receiptScanPrompt = ref('')
const savingReceipt = ref(false)
const savedReceipt = ref(false)
const errorReceipt = ref('')

onMounted(async () => {
  try {
    const items = await getAppSettings()
    for (const item of items) {
      if (item.key === 'llm_provider') llmProvider.value = item.value === 'vertex' ? 'vertex' : 'openai'
      if (item.key === 'openai_api_key') apiKeySet.value = item.value === '__SET__'
      if (item.key === 'openai_base_url') baseUrl.value = item.value
      if (item.key === 'openai_api_version') apiVersion.value = item.value
      if (item.key === 'vertex_project_id') vertexProjectId.value = item.value
      if (item.key === 'vertex_location') vertexLocation.value = item.value
      if (item.key === 'vertex_service_account_json') vertexSaJsonSet.value = item.value === '__SET__'
      if (item.key === 'openai_model') model.value = item.value
      if (item.key === 'ai_parse_prompt') aiParsePrompt.value = item.value
      if (item.key === 'suggest_llm_model') suggestLlmModel.value = item.value
      if (item.key === 'suggest_llm_prompt') suggestLlmPrompt.value = item.value
      if (item.key === 'embedding_model') embeddingModel.value = item.value
      if (item.key === 'embedding_similarity_threshold') distanceThreshold.value = item.value
      if (item.key === 'desc_search_threshold') descSearchThreshold.value = item.value
      if (item.key === 'suggest_enabled') suggestEnabled.value = item.value !== 'false'
      if (item.key === 'suggest_embedding_enabled') suggestEmbeddingEnabled.value = item.value !== 'false'
      if (item.key === 'suggest_llm_enabled') suggestLlmEnabled.value = item.value !== 'false'
      if (item.key === 'receipt_ocr_model') receiptModel.value = item.value
      if (item.key === 'receipt_ocr_prompt') receiptPrompt.value = item.value
      if (item.key === 'receipt_scan_prompt') receiptScanPrompt.value = item.value
    }
  } catch {
    errorBase.value = '設定の取得に失敗しました'
  } finally {
    loading.value = false
  }
  // バックグラウンドで再構築中なら進捗を再接続
  if (accountStore.currentAccountId) {
    _subscribeRebuildProgress()
    _subscribeDescRebuildProgress()
  }
})

onUnmounted(() => {
  // SSEだけ切断する（サーバタスクは継続）
  abortRef.value?.abort()
  abortRef.value = null
  descAbortRef.value?.abort()
  descAbortRef.value = null
})

async function handleResetPrompt(): Promise<void> {
  try {
    const defaultPrompt = await getDefaultPrompt()
    aiParsePrompt.value = defaultPrompt
  } catch {
    errorParse.value = 'デフォルトプロンプトの取得に失敗しました'
  }
}

async function handleSaveBase(): Promise<void> {
  savingBase.value = true
  savedBase.value = false
  errorBase.value = ''
  try {
    await updateAppSetting('llm_provider', llmProvider.value)
    if (llmProvider.value === 'vertex') {
      await updateAppSetting('vertex_project_id', vertexProjectId.value)
      await updateAppSetting('vertex_location', vertexLocation.value)
      if (vertexServiceAccountJson.value) {
        await updateAppSetting('vertex_service_account_json', vertexServiceAccountJson.value)
        vertexSaJsonSet.value = true
        vertexServiceAccountJson.value = ''
      }
    } else {
      if (apiKey.value) {
        await updateAppSetting('openai_api_key', apiKey.value)
        apiKeySet.value = true
        apiKey.value = ''
      }
      await updateAppSetting('openai_base_url', baseUrl.value)
      await updateAppSetting('openai_api_version', apiVersion.value)
    }
    savedBase.value = true
  } catch {
    errorBase.value = '保存に失敗しました'
  } finally {
    savingBase.value = false
  }
}

async function handleSaveParse(): Promise<void> {
  savingParse.value = true
  savedParse.value = false
  errorParse.value = ''
  try {
    await updateAppSetting('openai_model', model.value)
    await updateAppSetting('ai_parse_prompt', aiParsePrompt.value)
    savedParse.value = true
  } catch {
    errorParse.value = '保存に失敗しました'
  } finally {
    savingParse.value = false
  }
}

async function handleResetSuggestPrompt(): Promise<void> {
  try {
    const defaultPrompt = await getDefaultSuggestPrompt()
    suggestLlmPrompt.value = defaultPrompt
  } catch {
    errorSuggest.value = 'デフォルトプロンプトの取得に失敗しました'
  }
}

async function handleSaveSuggest(): Promise<void> {
  savingSuggest.value = true
  savedSuggest.value = false
  errorSuggest.value = ''
  try {
    await updateAppSetting('suggest_enabled', suggestEnabled.value ? 'true' : 'false')
    await updateAppSetting('suggest_embedding_enabled', suggestEmbeddingEnabled.value ? 'true' : 'false')
    await updateAppSetting('suggest_llm_enabled', suggestLlmEnabled.value ? 'true' : 'false')
    await updateAppSetting('suggest_llm_model', suggestLlmModel.value)
    await updateAppSetting('suggest_llm_prompt', suggestLlmPrompt.value)
    await updateAppSetting('embedding_similarity_threshold', distanceThreshold.value)
    savedSuggest.value = true
  } catch {
    errorSuggest.value = '保存に失敗しました'
  } finally {
    savingSuggest.value = false
  }
}

async function handleSaveEmbedding(): Promise<void> {
  savingEmbedding.value = true
  savedEmbedding.value = false
  errorEmbedding.value = ''
  try {
    await updateAppSetting('embedding_model', embeddingModel.value)
    savedEmbedding.value = true
  } catch {
    errorEmbedding.value = '保存に失敗しました'
  } finally {
    savingEmbedding.value = false
  }
}

const savedDescSearch = ref(false)
const errorDescSearch = ref('')

async function handleSaveDescSearch(): Promise<void> {
  savedDescSearch.value = false
  errorDescSearch.value = ''
  try {
    await updateAppSetting('desc_search_threshold', descSearchThreshold.value)
    savedDescSearch.value = true
  } catch {
    errorDescSearch.value = '保存に失敗しました'
  }
}

async function handleResetReceiptPrompt(): Promise<void> {
  try {
    const defaultPrompt = await getDefaultReceiptPrompt()
    receiptPrompt.value = defaultPrompt
  } catch {
    errorReceipt.value = 'デフォルトプロンプトの取得に失敗しました'
  }
}

async function handleSaveReceipt(): Promise<void> {
  savingReceipt.value = true
  savedReceipt.value = false
  errorReceipt.value = ''
  try {
    await updateAppSetting('receipt_ocr_model', receiptModel.value)
    await updateAppSetting('receipt_ocr_prompt', receiptPrompt.value)
    await updateAppSetting('receipt_scan_model', receiptModel.value)
    await updateAppSetting('receipt_scan_prompt', receiptScanPrompt.value)
    savedReceipt.value = true
  } catch {
    errorReceipt.value = '保存に失敗しました'
  } finally {
    savingReceipt.value = false
  }
}

async function handleResetReceiptScanPrompt(): Promise<void> {
  try {
    const defaultPrompt = await getDefaultReceiptScanPrompt()
    receiptScanPrompt.value = defaultPrompt
  } catch {
    errorReceipt.value = 'デフォルトプロンプトの取得に失敗しました'
  }
}

function _subscribeRebuildProgress(): void {
  if (!accountStore.currentAccountId) return
  const controller = new AbortController()
  abortRef.value = controller
  streamRebuildProgress(
    accountStore.currentAccountId,
    (event) => {
      if (event.type === 'running') {
        rebuilding.value = true
        rebuildCurrent.value = event.current
        rebuildTotal.value = event.total
        rebuildErrors.value = event.errors
      } else if (event.type === 'done') {
        rebuilding.value = false
        rebuildDone.value = true
        rebuildCurrent.value = event.processed
        rebuildTotal.value = event.total
        rebuildErrors.value = event.errors
        abortRef.value = null
      } else if (event.type === 'canceled') {
        rebuilding.value = false
        abortRef.value = null
      } else if (event.type === 'error') {
        rebuilding.value = false
        errorSuggest.value = event.last_error || 'Embedding再構築に失敗しました'
        abortRef.value = null
      } else {
        // idle: 再構築なし
        abortRef.value = null
      }
    },
    controller.signal,
  ).catch((e) => {
    if (!(e instanceof Error && e.name === 'AbortError')) {
      rebuilding.value = false
    }
    abortRef.value = null
  })
}

async function handleRebuildEmbeddings(): Promise<void> {
  if (!accountStore.currentAccountId) return

  // 既存のSSE接続を切断
  abortRef.value?.abort()
  abortRef.value = null

  rebuildCurrent.value = 0
  rebuildTotal.value = 0
  rebuildErrors.value = 0
  rebuildDone.value = false
  errorSuggest.value = ''
  savedSuggest.value = false

  try {
    await startRebuildEmbeddings(accountStore.currentAccountId)
  } catch (e) {
    errorSuggest.value = e instanceof Error ? e.message : 'Embedding再構築の開始に失敗しました'
    return
  }

  rebuilding.value = true
  _subscribeRebuildProgress()
}

async function handleStopRebuild(): Promise<void> {
  if (!accountStore.currentAccountId) return

  // SSEだけ切断（サーバタスクは後でキャンセル）
  abortRef.value?.abort()
  abortRef.value = null
  rebuilding.value = false

  try {
    await stopRebuildEmbeddings(accountStore.currentAccountId)
  } catch {
    // キャンセル要求失敗は無視
  }
}

// ---------------------------------------------------------------------------
// 商品名 Embedding 再構築
// ---------------------------------------------------------------------------

function _subscribeDescRebuildProgress(): void {
  if (!accountStore.currentAccountId) return
  const controller = new AbortController()
  descAbortRef.value = controller
  streamDescRebuildProgress(
    accountStore.currentAccountId,
    (event) => {
      if (event.type === 'running') {
        descRebuilding.value = true
        descRebuildCurrent.value = event.current
        descRebuildTotal.value = event.total
        descRebuildErrors.value = event.errors
      } else if (event.type === 'done') {
        descRebuilding.value = false
        descRebuildDone.value = true
        descRebuildCurrent.value = event.processed
        descRebuildTotal.value = event.total
        descRebuildErrors.value = event.errors
        descAbortRef.value = null
      } else if (event.type === 'canceled') {
        descRebuilding.value = false
        descAbortRef.value = null
      } else if (event.type === 'error') {
        descRebuilding.value = false
        errorEmbedding.value = event.last_error || '商品名Embedding再構築に失敗しました'
        descAbortRef.value = null
      } else {
        descAbortRef.value = null
      }
    },
    controller.signal,
  ).catch((e) => {
    if (!(e instanceof Error && e.name === 'AbortError')) {
      descRebuilding.value = false
    }
    descAbortRef.value = null
  })
}

async function handleRebuildDescEmbeddings(): Promise<void> {
  if (!accountStore.currentAccountId) return

  descAbortRef.value?.abort()
  descAbortRef.value = null

  descRebuildCurrent.value = 0
  descRebuildTotal.value = 0
  descRebuildErrors.value = 0
  descRebuildDone.value = false
  errorEmbedding.value = ''

  try {
    await startRebuildDescriptionEmbeddings(accountStore.currentAccountId)
  } catch (e) {
    errorEmbedding.value = e instanceof Error ? e.message : '商品名Embedding再構築の開始に失敗しました'
    return
  }

  descRebuilding.value = true
  _subscribeDescRebuildProgress()
}

async function handleStopDescRebuild(): Promise<void> {
  if (!accountStore.currentAccountId) return

  descAbortRef.value?.abort()
  descAbortRef.value = null
  descRebuilding.value = false

  try {
    await stopRebuildDescriptionEmbeddings(accountStore.currentAccountId)
  } catch {
    // キャンセル要求失敗は無視
  }
}
</script>

<style scoped>
.ai-settings-section {
  background: #fff;
  border-radius: 12px;
  padding: 1rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.section-title {
  font-size: 0.95rem;
  font-weight: 700;
  color: #111827;
  margin: 0 0 1rem;
}

.subsection {
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  padding: 0.75rem 1rem;
  margin-bottom: 1rem;
}

.subsection:last-child {
  margin-bottom: 0;
}

.sub-group {
  border-left: 3px solid #e5e7eb;
  padding-left: 0.75rem;
  margin-bottom: 0.75rem;
}

.sub-group:last-child {
  margin-bottom: 0;
}

.sub-group-title {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
  margin: 0 0 0.25rem;
}

.subsection-title {
  font-size: 0.8rem;
  font-weight: 700;
  color: #374151;
  margin: 0 0 0.25rem;
}

.subsection-desc {
  font-size: 0.72rem;
  color: #9ca3af;
  margin: 0 0 0.75rem;
}

.loading-text {
  font-size: 0.85rem;
  color: #6b7280;
}

.setting-row {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  margin-bottom: 0.75rem;
}

.setting-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #6b7280;
}

.setting-hint {
  font-size: 0.7rem;
  color: #9ca3af;
}

.input-group {
  display: flex;
  gap: 0.4rem;
}

.setting-input {
  flex: 1;
  padding: 0.5rem 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  font-size: 0.85rem;
  color: #111827;
  background: #f9fafb;
}

.setting-textarea {
  width: 100%;
  padding: 0.5rem 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  font-size: 0.8rem;
  font-family: 'SF Mono', 'Monaco', 'Menlo', 'Consolas', monospace;
  color: #111827;
  background: #f9fafb;
  resize: vertical;
  line-height: 1.5;
  box-sizing: border-box;
}

.prompt-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.reset-btn {
  padding: 0.25rem 0.6rem;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #f9fafb;
  color: #6b7280;
  font-size: 0.7rem;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.2s, color 0.2s;
}

.reset-btn:hover {
  background: #e5e7eb;
  color: #374151;
}

.toggle-btn {
  padding: 0.5rem 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #f9fafb;
  color: #374151;
  font-size: 0.75rem;
  cursor: pointer;
  white-space: nowrap;
}

.action-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-top: 0.5rem;
  flex-wrap: wrap;
}

.save-btn {
  padding: 0.5rem 1.25rem;
  background: var(--theme-color);
  color: #fff;
  border: none;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 0.2s;
}

.save-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.rebuild-btn {
  padding: 0.5rem 1rem;
  background: #f9fafb;
  color: #374151;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s, color 0.2s;
}

.rebuild-btn:hover:not(:disabled) {
  background: #e5e7eb;
}

.rebuild-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.toggle-row {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  cursor: default;
}

.toggle-switch {
  position: relative;
  width: 2.4rem;
  height: 1.3rem;
  border-radius: 99px;
  border: none;
  background: #d1d5db;
  cursor: pointer;
  padding: 0;
  transition: background 0.2s;
  flex-shrink: 0;
}

.toggle-switch.active {
  background: var(--theme-color);
}

.toggle-thumb {
  position: absolute;
  top: 0.15rem;
  left: 0.15rem;
  width: 1rem;
  height: 1rem;
  border-radius: 50%;
  background: #fff;
  transition: left 0.2s;
}

.toggle-switch.active .toggle-thumb {
  left: 1.25rem;
}

.toggle-label {
  font-size: 0.8rem;
  color: #374151;
}

.stop-btn {
  padding: 0.5rem 1rem;
  background: #fee2e2;
  color: #dc2626;
  border: 1px solid #fca5a5;
  border-radius: 8px;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s;
}

.stop-btn:hover {
  background: #fecaca;
}

.saved-msg {
  font-size: 0.8rem;
  color: #16a34a;
  font-weight: 600;
}

.progress-msg {
  font-size: 0.8rem;
  color: #2563eb;
  font-weight: 600;
}

.error-count {
  color: #dc2626;
}

.error-msg {
  font-size: 0.8rem;
  color: #dc2626;
  font-weight: 600;
}
</style>

