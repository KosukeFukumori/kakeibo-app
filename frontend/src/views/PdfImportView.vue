<template>
  <div
    class="pdf-import-view"
    @dragenter.prevent="onDragEnter"
    @dragover.prevent
    @dragleave.prevent="onDragLeave"
    @drop.prevent="onDrop"
  >
    <!-- タイトル -->
    <h1 class="page-title">カード明細から登録</h1>

    <!-- ファイル選択 + 登録先カード -->
    <div class="setup-card">
      <!-- ドラッグ中のオーバーレイ（setup-cardと同じ位置・サイズで表示） -->
      <div v-if="isDragOver" class="drop-overlay">
        <span class="drop-overlay-text">ここにドロップして読み込み</span>
      </div>

      <div class="setup-fields">
        <!-- 登録先カード -->
        <div class="setup-col">
          <label class="setup-label">登録先カード</label>
          <select
            v-model="selectedPaymentMethodId"
            class="setup-select"
            @change="onCardChange"
          >
            <option value="" disabled>カードを選択してください</option>
            <option v-for="pm in creditCards" :key="pm.id" :value="pm.id">
              {{ pm.name }}
            </option>
          </select>
        </div>

        <!-- ファイル選択 -->
        <div class="setup-col">
          <label class="setup-label">PDF / 画像ファイル</label>
          <div class="file-select-area">
            <input
              ref="fileInputRef"
              type="file"
              accept=".pdf,application/pdf,image/*,.jpg,.jpeg,.png,.gif,.webp"
              class="file-input"
              @change="onFileChange"
            />
            <button class="file-btn" :class="{ 'file-btn--active': !!selectedFile }" @click="fileInputRef?.click()">
              {{ selectedFile ? selectedFile.name : 'PDF / 画像を選択' }}
            </button>
          </div>
          <p class="file-hint">JPEG・PNG・GIF・WebP・PDF に対応</p>
        </div>
      </div>
    </div>

    <!-- エラー -->
    <div v-if="parseError" class="error-banner">{{ parseError }}</div>

    <!-- ストリーミングプレビュー -->
    <div v-if="isAiParsing" class="streaming-preview">
      <!-- ステータス -->
      <div class="stream-status">
        <div class="stream-spinner"></div>
        <div class="stream-status-body">
          <span class="stream-status-text">
            {{ streamingText ? '明細を読み取っています…' : 'AIの応答を待っています…' }}
          </span>
          <span v-if="streamPreviewItems.length > 0" class="stream-badge">
            {{ streamPreviewItems.length }}件 検出
          </span>
          <span v-if="!selectedPaymentMethodId" class="stream-card-hint">
            この間に登録先カードを選択しておきましょう
          </span>
        </div>
      </div>

      <!-- プログレスバー -->
      <div class="stream-progress-track">
        <div class="stream-progress-bar"></div>
      </div>

      <!-- スケルトン行（アイテム未検出時） -->
      <div v-if="streamPreviewItems.length === 0" class="stream-skeleton-rows">
        <div v-for="i in 4" :key="i" class="stream-skeleton-row">
          <span class="skeleton-block skeleton-date"></span>
          <span class="skeleton-block skeleton-desc" :style="{ width: ['52%','38%','60%','44%'][i-1] }"></span>
          <span class="skeleton-block skeleton-amount"></span>
        </div>
      </div>

      <!-- 読み取り済みアイテム -->
      <TransitionGroup v-else name="stream-item" tag="div" class="stream-items">
        <div
          v-for="(item, idx) in streamPreviewItems"
          :key="idx"
          class="stream-item-row"
        >
          <span class="stream-item-date">{{ formatDateShort(item.transaction_date) }}</span>
          <span class="stream-item-desc">{{ item.description }}</span>
          <span class="stream-item-amount">¥{{ item.amount.toLocaleString() }}</span>
        </div>
      </TransitionGroup>

      <!-- ランニング合計 -->
      <div v-if="streamPreviewItems.length > 0" class="stream-total-row">
        <span class="stream-total-label">検出中の合計</span>
        <span class="stream-total-amount">¥{{ streamPreviewTotal.toLocaleString() }}</span>
      </div>
    </div>

    <!-- 解析結果 -->
    <template v-if="parseResult">
      <!-- 合計額照合 -->
      <div class="total-check-bar" :class="totalCheckStatus">
        <template v-if="totalCheckStatus === 'match'">
          <span class="total-check-icon"><Check :size="16" :stroke-width="2" /></span>
          読み取り明細の合計（{{ formatCurrency(parsedItemsTotal) }}）は家計簿の登録済み合計と一致しています。追加の登録は不要です。
        </template>
        <template v-else-if="totalCheckStatus === 'mismatch'">
          <div class="total-mismatch-header" @click="mismatchExpanded = !mismatchExpanded">
            <span class="total-check-icon"><TriangleAlert :size="16" :stroke-width="1.75" /></span>
            <span class="total-mismatch-text">
              読み取り明細の合計（{{ formatCurrency(parsedItemsTotal) }}）と
              家計簿の登録済み合計（{{ formatCurrency(kakeiboSettlementTotal ?? 0) }}）が異なります
            </span>
            <span class="total-expand-icon">
              <ChevronUp v-if="mismatchExpanded" :size="14" :stroke-width="1.75" />
              <ChevronDown v-else :size="14" :stroke-width="1.75" />
            </span>
          </div>
          <ul v-if="mismatchExpanded" class="mismatch-item-list">
            <li
              v-for="item in unmatchedKakeiboItems"
              :key="item.id"
              class="mismatch-item"
            >
              <span class="mismatch-date">{{ formatDateShort(item.transaction_date) }}</span>
              <span class="mismatch-desc">{{ item.description || '(メモなし)' }}</span>
              <span class="mismatch-amount">{{ formatCurrency(item.amount) }}</span>
            </li>
            <li v-if="unmatchedKakeiboItems.length === 0" class="mismatch-empty">
              マッチしなかった家計簿アイテムはありません
            </li>
          </ul>
        </template>
        <template v-else-if="totalCheckStatus === 'no-data'">
          <span class="total-check-icon">–</span>
          読み取り明細の合計: {{ formatCurrency(parsedItemsTotal) }}
          （家計簿に対応する引き落とし予定が見つかりません）
        </template>
      </div>

      <!-- アイテム一覧 -->
      <div class="items-card">
        <div class="items-header">
          <span class="items-count">{{ parseResult.items.length }}件</span>
          <span class="items-hint">登録するアイテムにチェックを入れてください</span>
          <div class="header-actions">
            <button class="select-all-btn" @click="selectAll(true)">全選択</button>
            <button class="select-all-btn" @click="selectAll(false)">全解除</button>
          </div>
        </div>

        <ul class="item-list">
          <li
            v-for="state in itemStates"
            :key="state.item.index"
            class="item-row"
            :class="{ 'item-off': !state.checked, 'date-out-of-range': isDateOutOfRange(state.editDate) }"
          >
            <!-- チェックボックス -->
            <input
              type="checkbox"
              class="item-check"
              :checked="state.checked"
              @change="state.checked = !state.checked"
            />

            <!-- メインコンテンツ -->
            <div class="item-content">
              <!-- 上段：説明 + 重複警告 -->
              <div class="item-top">
                <input
                  v-model="state.editDescription"
                  type="text"
                  class="item-desc-input"
                  @input="onItemDescInput(state)"
                />
                <button
                  v-if="state.item.duplicate_candidates.length > 0"
                  class="dup-warning"
                  :class="{ expanded: state.dupExpanded }"
                  @click="state.dupExpanded = !state.dupExpanded"
                >
                  登録済みかも
                </button>
              </div>

              <!-- 下段：日付 + 金額 -->
              <div class="item-bottom">
                <div class="item-date-col">
                  <input
                    v-model="state.editDate"
                    type="date"
                    class="item-date-input"
                    :class="{ 'item-date-input--warn': isDateOutOfRange(state.editDate) }"
                  /><span v-if="isDateOutOfRange(state.editDate)" class="date-warning-text"><TriangleAlert :size="16" :stroke-width="1.75" /></span>
                </div>
                <input
                  v-model.number="state.editAmount"
                  type="number"
                  class="item-amount-input"
                />
              </div>

              <!-- カテゴリ選択＋サジェストチップ -->
              <div class="item-category-row">
                <select v-model="state.categoryId" class="item-category-select">
                  <option :value="null">カテゴリなし</option>
                  <option v-for="cat in masterStore.categories" :key="cat.id" :value="cat.id">
                    {{ cat.icon ? cat.icon + ' ' : '' }}{{ cat.name }}
                  </option>
                </select>
                <span v-if="state.isSuggesting" class="item-suggest-loading">
                  <span class="spinner-tiny"></span>
                </span>
                <div v-else-if="state.suggestChips.length > 0" class="item-suggest-chips">
                  <span class="item-suggest-label">候補</span>
                  <button
                    v-for="s in state.suggestChips"
                    :key="s.category_id"
                    type="button"
                    class="item-suggest-chip"
                    :class="'suggest-' + s.confidence"
                    @click="state.categoryId = s.category_id; state.suggestChips = []"
                  >
                    {{ s.category_name }}
                  </button>
                </div>
              </div>

              <!-- 候補一覧（展開時） -->
              <ul v-if="state.dupExpanded" class="dup-list">
                <li
                  v-for="dup in state.item.duplicate_candidates"
                  :key="dup.id"
                  class="dup-item"
                >
                  <span class="dup-date">{{ formatDateShort(dup.transaction_date) }}</span>
                  <span class="dup-desc">{{ dup.description || '(メモなし)' }}</span>
                  <span class="dup-amount">{{ formatCurrency(dup.amount) }}</span>
                </li>
              </ul>
            </div>
          </li>
        </ul>

        <!-- 確定エリア -->
        <div class="confirm-area">
          <div class="confirm-main-row">
            <div class="settlement-date-row">
              <label class="settlement-date-label">引き落とし年月</label>
              <input
                v-model="editSettlementYearMonth"
                type="month"
                class="settlement-date-input"
              />
            </div>
            <button
              class="confirm-btn"
              :disabled="checkedCount === 0 || isConfirming"
              @click="handleConfirm"
            >
              {{ isConfirming ? '登録中...' : '確定して登録する' }}
            </button>
          </div>
          <p v-if="uncategorizedCheckedCount > 0" class="confirm-warn">
            チェック中の {{ uncategorizedCheckedCount }} 件にカテゴリが設定されていません
          </p>
          <p v-if="confirmError" class="confirm-error">{{ confirmError }}</p>
        </div>
      </div>
    </template>

    <!-- 登録完了メッセージ -->
    <div v-if="confirmResult" class="success-banner">
      {{ confirmResult.created_count }}件を登録しました
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Check, ChevronDown, ChevronUp, TriangleAlert } from '@lucide/vue'
import { useMasterStore } from '@/stores/master'
import { confirmImport, aiParsePdfStream, checkDuplicates } from '@/api/pdfImport'
import { listTransactionsBySettlement, suggestCategory } from '@/api/transactions'
import { formatCurrency } from '@/utils/format'

const SUGGEST_CONCURRENCY = Math.max(
  1,
  parseInt(import.meta.env.VITE_PDF_SUGGEST_CONCURRENCY ?? '10', 10) || 10,
)

/** タスク配列を最大 limit 並列で実行する */
async function runWithConcurrency(tasks: (() => Promise<void>)[], limit: number): Promise<void> {
  let index = 0
  async function worker(): Promise<void> {
    while (index < tasks.length) {
      const i = index++
      await tasks[i]!()
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, tasks.length) }, worker))
}
import { calculateSettlement } from '@/api/settlements'
import { useAccountStore } from '@/stores/account'
import { useConfirm } from '@/stores/confirm'
import { useTransactionFormStore } from '@/stores/transactionForm'
import type {
  PdfImportConfirmResponse,
  PdfImportParseResponse,
  PdfParsedItem,
  SettlementGroupItem,
} from '@/types'

const masterStore = useMasterStore()
const accountStore = useAccountStore()
const transactionFormStore = useTransactionFormStore()
const confirm = useConfirm()

const creditCards = computed(() =>
  masterStore.paymentMethods.filter((pm) => pm.type === 'credit_card'),
)

const selectedPaymentMethodId = ref<string>('')
const selectedFile = ref<File | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const isAiParsing = ref(false)
const streamingText = ref<string>('')

const isDragOver = ref(false)
let dragCounter = 0

const isConfirming = ref(false)
const parseError = ref<string | null>(null)
const confirmError = ref<string | null>(null)
const parseResult = ref<PdfImportParseResponse | null>(null)
const confirmResult = ref<PdfImportConfirmResponse | null>(null)
const kakeiboSettlementTotal = ref<number | null>(null)
const kakeiboCardGroupItems = ref<SettlementGroupItem[]>([])
const mismatchExpanded = ref(false)
const editSettlementYearMonth = ref<string>('')

interface SuggestChip {
  category_id: string
  category_name: string
  confidence: 'high' | 'medium' | 'low'
}

interface ItemState {
  item: PdfParsedItem
  checked: boolean
  dupExpanded: boolean
  editDate: string
  editDescription: string
  editAmount: number
  categoryId: string | null
  suggestChips: SuggestChip[]
  isSuggesting: boolean
}
const itemStates = ref<ItemState[]>([])

interface StreamPreviewItem {
  transaction_date: string
  description: string
  amount: number
}
const streamPreviewItems = ref<StreamPreviewItem[]>([])
const streamPreviewTotal = computed(() =>
  streamPreviewItems.value.reduce((sum, item) => sum + item.amount, 0),
)

const canParse = computed(() => !!selectedFile.value)
const checkedCount = computed(() => itemStates.value.filter((s) => s.checked).length)
const uncategorizedCheckedCount = computed(
  () => itemStates.value.filter((s) => s.checked && !s.categoryId).length,
)

// 読み取った明細の合計金額（チェック中のアイテムのみ、編集後の値）
const parsedItemsTotal = computed(() =>
  itemStates.value.filter((s) => s.checked).reduce((sum, s) => sum + s.editAmount, 0),
)

// 家計簿に登録済みのアイテムのうち、PDF明細の重複候補に一度もマッチしなかったもの
const unmatchedKakeiboItems = computed(() => {
  const matchedIds = new Set(
    itemStates.value.flatMap((s) => s.item.duplicate_candidates.map((d) => d.id)),
  )
  return kakeiboCardGroupItems.value.filter((item) => !matchedIds.has(item.id))
})

const totalCheckStatus = computed<'match' | 'mismatch' | 'no-data' | 'none'>(() => {
  if (!parseResult.value) return 'none'
  if (kakeiboSettlementTotal.value === null) return 'no-data'
  return parsedItemsTotal.value === kakeiboSettlementTotal.value
    ? 'match'
    : 'mismatch'
})

/**
 * 引き落とし年月が解析できなかった場合、取引日の中央値とカードの締め日設定から自動推定する
 */
async function inferSettlementYearMonth(items: PdfParsedItem[]): Promise<string> {
  if (items.length === 0) return ''
  const sorted = [...items].map((i) => i.transaction_date).sort()
  const medianDate = sorted[Math.floor(sorted.length / 2)] ?? ''
  if (!medianDate || !selectedPaymentMethodId.value) return ''
  try {
    const result = await calculateSettlement(accountStore.currentAccountId!, {
      transaction_date: medianDate,
      payment_method_id: selectedPaymentMethodId.value,
    })
    return result.settlement_month ?? ''
  } catch {
    return ''
  }
}

function onCardChange(): void {
  parseError.value = null
  confirmError.value = null
  if (parseResult.value) {
    // 解析結果はカード選択に依存しないため保持し、照合情報のみ再取得する
    void fetchKakeiboSettlementTotal()
    void refreshDuplicateCandidates()
  }
}

/**
 * カード未選択のまま解析した場合、重複チェックがスキップされているため、
 * カード選択（変更）時に選択中カードで重複を再チェックして各アイテムに反映する
 */
async function refreshDuplicateCandidates(): Promise<void> {
  if (!selectedPaymentMethodId.value || itemStates.value.length === 0) return
  try {
    const results = await checkDuplicates(
      accountStore.currentAccountId!,
      itemStates.value.map((s) => ({
        index: s.item.index,
        transaction_date: s.editDate,
        amount: s.editAmount,
      })),
      selectedPaymentMethodId.value,
    )
    const byIndex = new Map(results.map((r) => [r.index, r.duplicate_candidates]))
    for (const state of itemStates.value) {
      state.item.duplicate_candidates = byIndex.get(state.item.index) ?? state.item.duplicate_candidates
    }
  } catch {
    // 取得失敗時は既存の重複候補を維持
  }
}

function onFileChange(e: Event): void {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  // キャンセル時（ファイル未選択）は状態を変更しない
  if (!file) return
  applySelectedFile(file)
}

function applySelectedFile(file: File): void {
  selectedFile.value = file
  parseResult.value = null
  confirmResult.value = null
  parseError.value = null
  void handleAiParse()
}

function onDragEnter(): void {
  dragCounter++
  isDragOver.value = true
}

function onDragLeave(): void {
  dragCounter--
  if (dragCounter <= 0) {
    dragCounter = 0
    isDragOver.value = false
  }
}

function onDrop(e: DragEvent): void {
  dragCounter = 0
  isDragOver.value = false
  const file = e.dataTransfer?.files?.[0]
  if (!file) return
  applySelectedFile(file)
}


async function handleAiParse(): Promise<void> {
  if (!canParse.value || !selectedFile.value) return
  isAiParsing.value = true
  parseError.value = null
  parseResult.value = null
  confirmResult.value = null
  mismatchExpanded.value = false
  streamingText.value = ''
  streamPreviewItems.value = []
  try {
    const result = await aiParsePdfStream(
      accountStore.currentAccountId!,
      selectedFile.value,
      selectedPaymentMethodId.value,
      (delta) => {
        streamingText.value += delta
      },
    )
    streamingText.value = ''
    if (result.document_type === 'receipt' && await redirectToReceiptIfConfirmed(selectedFile.value)) {
      return
    }
    parseResult.value = result
    editSettlementYearMonth.value = result.settlement_year_month ?? await inferSettlementYearMonth(result.items)

    itemStates.value = result.items.map((item) => ({
      item,
      checked: item.default_import && item.duplicate_candidates.length === 0,
      dupExpanded: false,
      editDate: item.transaction_date,
      editDescription: item.description,
      editAmount: item.amount,
      categoryId: null,
      suggestChips: [],
      isSuggesting: false,
    }))

    await fetchKakeiboSettlementTotal()
    // 解析リクエスト送信後にカードを選択した場合、重複チェックが未実施のため再チェックする
    void refreshDuplicateCandidates()
    void runSuggestionsForItems(itemStates.value)
  } catch (e: unknown) {
    streamingText.value = ''
    const msg = e instanceof Error ? e.message : 'AIによるPDF解析に失敗しました。'
    parseError.value = msg
  } finally {
    isAiParsing.value = false
  }
}

/**
 * レシートと判定されたファイルを、取引登録のレシート読み取りに回すか確認する。
 * 回した場合は true を返し、この画面の選択状態をリセットする。
 */
async function redirectToReceiptIfConfirmed(file: File): Promise<boolean> {
  const ok = await confirm(
    'レシートのようです。取引登録（レシート読み取り）で登録しますか？',
    { confirmLabel: '取引登録へ', cancelLabel: 'カード明細として続ける' },
  )
  if (!ok) return false
  transactionFormStore.open({ receiptFile: file })
  selectedFile.value = null
  if (fileInputRef.value) fileInputRef.value.value = ''
  itemStates.value = []
  return true
}

/** description からサジェストチップを取得する共通ロジック */
async function fetchSuggestChips(description: string, signal?: AbortSignal): Promise<SuggestChip[]> {
  const accountId = accountStore.currentAccountId
  if (!accountId || !description || description.length < 2) return []
  // Phase 1: テキストマッチ + Embedding
  let results = await suggestCategory(accountId, description, 'expense', signal, 'text_and_embedding')
  // Phase 2: 結果なしの場合は LLM にフォールバック
  if (results.length === 0) {
    results = await suggestCategory(accountId, description, 'expense', signal, 'llm')
  }
  const seen = new Set<string>()
  return results
    .filter((r) => {
      if (!r.category_id || seen.has(r.category_id)) return false
      seen.add(r.category_id)
      return true
    })
    .slice(0, 2)
    .map((r) => ({
      category_id: r.category_id!,
      category_name: r.category_name ?? '',
      confidence: r.confidence,
    }))
}

/** 各アイテムのカテゴリを並列数制限付きでサジェストする */
async function runSuggestionsForItems(states: ItemState[]): Promise<void> {
  const tasks = states
    .filter((s) => s.editDescription && s.editDescription.length >= 2)
    .map((state) => async () => {
      state.isSuggesting = true
      try {
        state.suggestChips = await fetchSuggestChips(state.editDescription)
      } catch {
        state.suggestChips = []
      } finally {
        state.isSuggesting = false
      }
    })
  await runWithConcurrency(tasks, SUGGEST_CONCURRENCY)
}

/** description 編集時の再推測（デバウンス + AbortController付き） */
const DESC_SUGGEST_DEBOUNCE_MS = 600
const _descSuggestTimers = new Map<number, ReturnType<typeof setTimeout>>()
const _descSuggestAborts = new Map<number, AbortController>()

function onItemDescInput(state: ItemState): void {
  const idx = state.item.index

  // 前のデバウンスタイマーをキャンセル
  const existingTimer = _descSuggestTimers.get(idx)
  if (existingTimer !== undefined) clearTimeout(existingTimer)

  // 前のリクエストをキャンセル
  _descSuggestAborts.get(idx)?.abort()
  _descSuggestAborts.delete(idx)

  state.suggestChips = []

  if (!state.editDescription || state.editDescription.length < 2) {
    state.isSuggesting = false
    return
  }

  _descSuggestTimers.set(
    idx,
    setTimeout(async () => {
      _descSuggestTimers.delete(idx)

      const controller = new AbortController()
      _descSuggestAborts.set(idx, controller)
      const { signal } = controller

      state.isSuggesting = true
      try {
        state.suggestChips = await fetchSuggestChips(state.editDescription, signal)
      } catch (err) {
        // AbortError はキャンセルなので無視
        if (err instanceof Error && err.name !== 'AbortError' && err.name !== 'CanceledError') {
          state.suggestChips = []
        }
      } finally {
        // abort済みのリクエストは isSuggesting をリセットしない
        if (!signal.aborted) {
          state.isSuggesting = false
          _descSuggestAborts.delete(idx)
        }
      }
    }, DESC_SUGGEST_DEBOUNCE_MS),
  )
}

async function fetchKakeiboSettlementTotal(): Promise<void> {
  kakeiboSettlementTotal.value = null
  kakeiboCardGroupItems.value = []
  const yearMonth = editSettlementYearMonth.value
  if (!yearMonth) return

  try {
    const settlementItems = await listTransactionsBySettlement(accountStore.currentAccountId!, yearMonth)
    const cardGroup = settlementItems.find(
      (item) =>
        item.is_card_group &&
        item.payment_method_id === selectedPaymentMethodId.value &&
        item.display_date.startsWith(yearMonth),
    )
    kakeiboSettlementTotal.value = cardGroup?.amount ?? null
    kakeiboCardGroupItems.value = cardGroup?.items ?? []
  } catch {
    // 取得失敗時は照合しない
  }
}

function selectAll(checked: boolean): void {
  for (const state of itemStates.value) {
    state.checked = checked
  }
}


async function handleConfirm(): Promise<void> {
  if (checkedCount.value === 0 || isConfirming.value) return
  if (!selectedPaymentMethodId.value) {
    confirmError.value = '登録先カードを選択してください'
    return
  }
  confirmError.value = null
  isConfirming.value = true
  try {
    const items = itemStates.value
      .filter((s) => s.checked)
      .map((s) => ({
        transaction_date: s.editDate,
        description: s.editDescription,
        amount: s.editAmount,
        payment_method_id: selectedPaymentMethodId.value,
        category_id: s.categoryId,
      }))

    confirmResult.value = await confirmImport(accountStore.currentAccountId!, {
      items,
      settlement_year_month: editSettlementYearMonth.value || null,
    })
    parseResult.value = null
    itemStates.value = []
  } catch {
    confirmError.value = '登録に失敗しました。もう一度お試しください。'
  } finally {
    isConfirming.value = false
  }
}

/**
 * 取引日が現在から2年以上離れている場合は true を返す
 */
function isDateOutOfRange(dateStr: string): boolean {
  if (!dateStr) return false
  const d = new Date(dateStr)
  if (isNaN(d.getTime())) return false
  const today = new Date()
  const minDate = new Date(today.getFullYear() - 2, today.getMonth(), today.getDate())
  const maxDate = new Date(today.getFullYear() + 2, today.getMonth(), today.getDate())
  return d < minDate || d > maxDate
}

function formatDateShort(dateStr: string): string {
  const parts = dateStr.split('-')
  const m = parseInt(parts[1] ?? '0', 10)
  const d = parseInt(parts[2] ?? '0', 10)
  return `${m}/${d}`
}

/**
 * ストリーミング JSON からアイテムをインクリメンタルに抽出する。
 * LLM が structured output で返す JSON の items 配列内の完了オブジェクトを
 * ブレース深度追跡で検出し、パースできたものだけ返す。
 */
function extractStreamItems(text: string): StreamPreviewItem[] {
  const items: StreamPreviewItem[] = []
  const arrStart = text.indexOf('"items"')
  if (arrStart === -1) return items
  const bracketStart = text.indexOf('[', arrStart)
  if (bracketStart === -1) return items

  let i = bracketStart + 1
  while (i < text.length) {
    while (i < text.length && /[\s,]/.test(text.charAt(i))) i++
    if (i >= text.length || text.charAt(i) === ']') break
    if (text.charAt(i) !== '{') break

    let depth = 0
    const objStart = i
    let inStr = false
    let esc = false
    for (; i < text.length; i++) {
      const ch = text.charAt(i)
      if (esc) { esc = false; continue }
      if (ch === '\\' && inStr) { esc = true; continue }
      if (ch === '"') { inStr = !inStr; continue }
      if (inStr) continue
      if (ch === '{') depth++
      else if (ch === '}') {
        depth--
        if (depth === 0) {
          i++
          try {
            const obj = JSON.parse(text.substring(objStart, i))
            if (
              typeof obj.transaction_date === 'string' &&
              typeof obj.description === 'string' &&
              typeof obj.amount === 'number'
            ) {
              items.push({
                transaction_date: obj.transaction_date,
                description: obj.description,
                amount: obj.amount,
              })
            }
          } catch { /* incomplete */ }
          break
        }
      }
    }
    if (depth > 0) break
  }
  return items
}

watch(streamingText, (text) => {
  streamPreviewItems.value = text ? extractStreamItems(text) : []
})

watch(editSettlementYearMonth, () => {
  if (parseResult.value) {
    void fetchKakeiboSettlementTotal()
  }
})

onMounted(async () => {
  if (!accountStore.isLoaded) {
    await accountStore.fetchAccounts()
  }
  if (!masterStore.isLoaded) {
    await masterStore.fetchAll()
  }
})
</script>

<style scoped>
.pdf-import-view {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.drop-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  border: 2px dashed #7c3aed;
  border-radius: 12px;
  background: rgba(124, 58, 237, 0.08);
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}

.drop-overlay-text {
  padding: 0.5rem 1rem;
  border-radius: 999px;
  background: #ffffff;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  color: #5b21b6;
  font-size: 0.95rem;
  font-weight: 700;
}



.page-title {
  font-size: 1.1rem;
  font-weight: 700;
  color: #111827;
  margin: 0;
}

.file-hint {
  font-size: 0.75rem;
  color: #9ca3af;
  margin: 0;
}

.setup-card {
  position: relative;
  background: #fff;
  border-radius: 12px;
  padding: 1rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.setup-fields {
  display: flex;
  gap: 1.5rem;
}

.setup-col {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  flex: 1;
  min-width: 0;
}

@media (max-width: 480px) {
  .setup-fields {
    flex-direction: column;
  }
}

.setup-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #6b7280;
}

.setup-select {
  padding: 0.5rem 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #f9fafb;
  color: #374151;
  font-size: 0.875rem;
  cursor: pointer;
  appearance: auto;
  width: 100%;
}

.file-select-area {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  width: 100%;
}

.file-input {
  display: none;
}

.file-btn {
  padding: 0.5rem 1rem;
  border: 1px dashed #9ca3af;
  border-radius: 8px;
  background: #f9fafb;
  color: #374151;
  font-size: 0.875rem;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: left;
  width: 100%;
}

.file-btn--active {
  border-style: solid;
  border-color: #7c3aed;
  color: #5b21b6;
  background: #f5f3ff;
}

.file-hint--warn {
  color: #d97706;
}

.error-banner {
  background: #fef2f2;
  border: 1px solid #fca5a5;
  border-radius: 8px;
  padding: 0.75rem 1rem;
  color: #dc2626;
  font-size: 0.875rem;
}

.success-banner {
  background: #f0fdf4;
  border: 1px solid #86efac;
  border-radius: 8px;
  padding: 0.75rem 1rem;
  color: #16a34a;
  font-size: 0.875rem;
  font-weight: 600;
}

.total-check-bar {
  border-radius: 8px;
  padding: 0.75rem 1rem;
  font-size: 0.875rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.total-check-bar.match,
.total-check-bar.no-data {
  flex-direction: row;
  align-items: center;
  gap: 0.5rem;
}

.total-check-bar.match {
  background: #f0fdf4;
  border: 1px solid #86efac;
  color: #16a34a;
}

.total-check-bar.mismatch {
  background: #fffbeb;
  border: 1px solid #fcd34d;
  color: #92400e;
}

.total-check-bar.no-data {
  background: #f9fafb;
  border: 1px solid #e5e7eb;
  color: #6b7280;
}

.total-check-icon {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
}

.total-mismatch-header {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  cursor: pointer;
  width: 100%;
}

.total-mismatch-text {
  flex: 1;
}

.total-expand-icon {
  display: inline-flex;
  align-items: center;
  color: #92400e;
  flex-shrink: 0;
}

.mismatch-item-list {
  list-style: none;
  margin: 0.5rem 0 0;
  padding: 0.5rem 0.75rem;
  background: #fef3c7;
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}

.mismatch-item {
  display: grid;
  grid-template-columns: 2.5rem 1fr auto;
  gap: 0 0.5rem;
  align-items: center;
  font-size: 0.8rem;
}

.mismatch-date {
  color: #78350f;
  font-weight: 600;
}

.mismatch-desc {
  color: #451a03;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mismatch-amount {
  color: #dc2626;
  font-weight: 700;
  white-space: nowrap;
}

.mismatch-empty {
  font-size: 0.75rem;
  color: #92400e;
}

.items-card {
  background: #fff;
  border-radius: 12px;
  padding: 1rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.items-header {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
  flex-wrap: wrap;
}

.items-count {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
}

.items-hint {
  font-size: 0.75rem;
  color: #6b7280;
  flex: 1;
}

.header-actions {
  display: flex;
  gap: 0.4rem;
}

.select-all-btn {
  font-size: 0.7rem;
  padding: 0.2rem 0.5rem;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #f9fafb;
  color: #374151;
  cursor: pointer;
}

.item-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
}

.item-row {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  padding: 0.5rem 0;
  border-bottom: 1px solid #f3f4f6;
}

.item-row.date-out-of-range {
  background: #fff5f5;
  border-left: 3px solid #ef4444;
  padding-left: 0.4rem;
  border-radius: 2px;
}

.item-row:last-child {
  border-bottom: none;
}

.item-row.item-off {
  opacity: 0.4;
}

.item-check {
  cursor: pointer;
  width: 1rem;
  height: 1rem;
  flex-shrink: 0;
  margin-top: 0.2rem;
}

.item-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.item-top {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  min-width: 0;
}

.item-bottom {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}

.item-date-input {
  font-size: 0.75rem;
  color: #374151;
  font-weight: 600;
  border: 1px solid transparent;
  border-radius: 4px;
  padding: 0.2rem 0.25rem;
  background: transparent;
  min-width: 0;
}

.item-date-input--warn {
  border-color: #ef4444 !important;
  background: #fef2f2 !important;
  color: #b91c1c;
}

.item-date-col {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 0.1rem;
}

.date-warning-text {
  display: inline-flex;
  align-items: center;
  color: #d97706;
  line-height: 1;
  flex-shrink: 0;
}

.item-date-input:hover,
.item-date-input:focus {
  border-color: #d1d5db;
  background: #f9fafb;
  outline: none;
}

.item-desc-input {
  flex: 1;
  min-width: 0;
  font-size: 0.85rem;
  color: #111827;
  border: 1px solid transparent;
  border-radius: 4px;
  padding: 0.2rem 0.35rem;
  background: transparent;
}

.item-desc-input:hover,
.item-desc-input:focus {
  border-color: #d1d5db;
  background: #f9fafb;
  outline: none;
}

.item-amount-input {
  margin-left: auto;
  font-size: 0.9rem;
  font-weight: 700;
  color: #dc2626;
  border: 1px solid transparent;
  border-radius: 4px;
  padding: 0.2rem 0.35rem;
  background: transparent;
  text-align: right;
  width: 6rem;
  min-width: 0;
  -moz-appearance: textfield;
}

.item-amount-input::-webkit-inner-spin-button,
.item-amount-input::-webkit-outer-spin-button {
  -webkit-appearance: none;
  margin: 0;
}

.item-amount-input:hover,
.item-amount-input:focus {
  border-color: #d1d5db;
  background: #f9fafb;
  outline: none;
}

.settlement-date-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.settlement-date-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #6b7280;
  white-space: nowrap;
}

.settlement-date-input {
  font-size: 0.875rem;
  color: #374151;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  padding: 0.35rem 0.5rem;
  background: #f9fafb;
}

.date-warning {
  display: none;
}

.dup-warning {
  font-size: 0.6rem;
  padding: 0.15rem 0.4rem;
  border: 1px solid #fcd34d;
  border-radius: 4px;
  background: #fffbeb;
  color: #92400e;
  white-space: nowrap;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.15s;
}

.dup-warning.expanded {
  background: #fef3c7;
}

.item-category-row {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-wrap: wrap;
  padding: 0.1rem 0;
}

.item-category-select {
  font-size: 0.75rem;
  color: #374151;
  border: 1px solid transparent;
  border-radius: 4px;
  padding: 0.15rem 0.25rem;
  background: transparent;
  max-width: 160px;
  cursor: pointer;
}

.item-category-select:hover,
.item-category-select:focus {
  border-color: #d1d5db;
  background: #f9fafb;
  outline: none;
}

.item-suggest-loading {
  display: flex;
  align-items: center;
}

.spinner-tiny {
  display: inline-block;
  width: 10px;
  height: 10px;
  border: 2px solid #ccc;
  border-top-color: #666;
  border-radius: 50%;
  animation: tiny-spin 0.6s linear infinite;
}

@keyframes tiny-spin {
  to { transform: rotate(360deg); }
}

.item-suggest-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.item-suggest-label {
  font-size: 0.65rem;
  color: #9ca3af;
  font-weight: 600;
  letter-spacing: 0.03em;
  flex-shrink: 0;
}

.item-suggest-chip {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px 8px;
  border-radius: 12px;
  border: 1px dashed #9ca3af;
  background: #fff;
  color: #374151;
  font-size: 0.7rem;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 0.15s, color 0.15s, background 0.15s;
}

.item-suggest-chip:hover {
  border-style: solid;
  background: #f3f4f6;
}

.item-suggest-chip.suggest-high,
.item-suggest-chip.suggest-medium,
.item-suggest-chip.suggest-low {
  border-color: #f59e0b;
  color: #92400e;
}

.item-suggest-chip.suggest-high:hover,
.item-suggest-chip.suggest-medium:hover,
.item-suggest-chip.suggest-low:hover {
  background: #fffbeb;
  border-style: solid;
}

.dup-list {
  list-style: none;
  margin: 0.25rem 0 0;
  padding: 0.5rem 0.75rem;
  background: #fffbeb;
  border: 1px solid #fcd34d;
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.dup-item {
  display: grid;
  grid-template-columns: 2.5rem 1fr auto;
  gap: 0 0.5rem;
  align-items: center;
  font-size: 0.75rem;
}

.dup-date {
  color: #6b7280;
  font-weight: 600;
}

.dup-desc {
  color: #374151;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dup-amount {
  color: #dc2626;
  font-weight: 600;
  white-space: nowrap;
}

.confirm-area {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-top: 1rem;
  padding-top: 0.75rem;
  border-top: 1px solid #f3f4f6;
}

.confirm-main-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.confirm-btn {
  padding: 0.625rem 1.25rem;
  background: #059669;
  color: #fff;
  border: none;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 0.2s;
}

.confirm-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.confirm-warn {
  margin: 0;
  font-size: 0.8rem;
  color: #d97706;
  text-align: right;
}

.confirm-error {
  margin: 0;
  font-size: 0.85rem;
  color: #dc2626;
  font-weight: 600;
  text-align: right;
}

@media (min-width: 768px) {
  .page-title {
    font-size: 1.25rem;
  }

  .setup-card {
    padding: 1.25rem 1.5rem;
  }

  .item-row {
    display: grid;
    grid-template-columns: 1.5rem 8rem 1fr 7rem auto auto;
    gap: 0 0.35rem;
    align-items: center;
    padding: 0.4rem 0;
  }

  .item-check {
    margin-top: 0;
    grid-column: 1;
    grid-row: 1;
  }

  /* ラッパーdivを透過させてグリッドに直接参加させる */
  .item-content,
  .item-top,
  .item-bottom {
    display: contents;
  }

  .item-date-col {
    grid-column: 2;
    grid-row: 1;
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 0.1rem;
  }

  .item-date-input {
    width: auto;
  }

  .item-desc-input {
    flex: unset;
    font-size: 0.9rem;
    grid-column: 3;
    grid-row: 1;
    width: 100%;
  }

  .item-amount-input {
    margin-left: 0;
    font-size: 0.95rem;
    width: 7rem;
    grid-column: 4;
    grid-row: 1;
  }

  .date-warning {
    display: none;
  }

  .dup-warning {
    grid-column: 6;
    grid-row: 1;
    align-self: center;
  }

  .dup-list {
    grid-column: 1 / -1;
  }

  .item-category-row {
    grid-column: 1 / -1;
  }

}

/* ストリーミングプレビュー */
.streaming-preview {
  background: #fff;
  border: 1px solid #ede9fe;
  border-radius: 12px;
  padding: 1rem;
  box-shadow: 0 1px 4px rgba(124, 58, 237, 0.08);
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.stream-status {
  display: flex;
  align-items: center;
  gap: 0.625rem;
}

.stream-spinner {
  width: 18px;
  height: 18px;
  border: 2.5px solid #ede9fe;
  border-top-color: #7c3aed;
  border-radius: 50%;
  animation: stream-spin 0.8s linear infinite;
  flex-shrink: 0;
}

@keyframes stream-spin {
  to { transform: rotate(360deg); }
}

.stream-status-body {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.stream-status-text {
  font-size: 0.875rem;
  font-weight: 600;
  color: #374151;
}

.stream-badge {
  font-size: 0.7rem;
  font-weight: 700;
  color: #7c3aed;
  background: #f5f3ff;
  padding: 0.15rem 0.5rem;
  border-radius: 99px;
}

.stream-card-hint {
  font-size: 0.75rem;
  color: #9ca3af;
}

.stream-progress-track {
  height: 3px;
  background: #ede9fe;
  border-radius: 3px;
  overflow: hidden;
}

.stream-progress-bar {
  height: 100%;
  width: 30%;
  background: linear-gradient(90deg, #7c3aed, #a78bfa);
  border-radius: 3px;
  animation: stream-progress 1.5s ease-in-out infinite;
}

@keyframes stream-progress {
  0% { transform: translateX(-100%); }
  100% { transform: translateX(430%); }
}


.stream-skeleton-rows {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding-top: 0.25rem;
}

.stream-skeleton-row {
  display: grid;
  grid-template-columns: 2.5rem 1fr 4rem;
  gap: 0 0.5rem;
  align-items: center;
}

.skeleton-block {
  height: 0.7rem;
  border-radius: 4px;
  background: linear-gradient(90deg, #ede9fe 25%, #ddd6fe 50%, #ede9fe 75%);
  background-size: 200% 100%;
  animation: shimmer 1.4s infinite;
}

.skeleton-date {
  width: 2rem;
}

.skeleton-amount {
  width: 3.5rem;
  justify-self: end;
}

@keyframes shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}


.stream-items {
  display: flex;
  flex-direction: column;
  position: relative;
}

.stream-item-row {
  display: grid;
  grid-template-columns: 2.5rem 1fr auto;
  gap: 0 0.5rem;
  align-items: center;
  padding: 0.4rem 0.5rem;
  border-bottom: 1px solid #f3f4f6;
  font-size: 0.85rem;
}

.stream-item-row:last-child {
  border-bottom: none;
}

.stream-item-date {
  color: #6b7280;
  font-weight: 600;
  font-size: 0.8rem;
}

.stream-item-desc {
  color: #374151;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stream-item-amount {
  color: #dc2626;
  font-weight: 700;
  white-space: nowrap;
  font-size: 0.875rem;
}

.stream-item-enter-active {
  transition: all 0.35s ease-out;
}

.stream-item-enter-from {
  opacity: 0;
  transform: translateY(-6px);
}

.stream-item-move {
  transition: transform 0.3s ease;
}

.stream-total-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.5rem 0.5rem 0;
  border-top: 1px solid #ede9fe;
}

.stream-total-label {
  font-size: 0.8rem;
  color: #6b7280;
}

.stream-total-amount {
  font-size: 1rem;
  font-weight: 700;
  color: #374151;
}
</style>
