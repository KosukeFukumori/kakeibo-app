<template>
  <div class="modal-overlay">
    <div class="modal-content-wrapper">
    <div ref="modalContentRef" class="modal-content" @scroll="onModalScroll">
      <div class="modal-header">
        <h2>{{ isEdit ? '取引を編集' : isDuplicate ? '取引を複製' : '取引を追加' }}</h2>
        <div class="header-actions">
          <button
            v-if="isEdit && !isDeleted && !isCancelled"
            type="button"
            class="btn-header-action btn-header-duplicate"
            title="この取引を複製"
            :disabled="isSubmitting"
            @click="startDuplicate"
          ><Copy :size="14" :stroke-width="1.75" /> 複製</button>
          <button
            v-if="isEdit && !isDeleted"
            type="button"
            class="btn-header-action btn-header-delete"
            title="削除・取引キャンセル"
            :disabled="isSubmitting"
            @click="openActionPanel"
          ><Trash2 :size="14" :stroke-width="1.75" /> 削除</button>
          <button
            type="button"
            class="btn-header-action btn-close"
            title="閉じる"
            @click="requestClose"
          ><X :size="14" :stroke-width="1.75" /> 閉じる</button>
        </div>
      </div>

      <!-- 削除済みバナー -->
      <div v-if="isDeleted" class="deleted-banner">
        <span class="deleted-banner-icon" aria-hidden="true"><Trash2 :size="16" :stroke-width="1.75" /></span>
        <span class="deleted-banner-text">この取引は削除済みです</span>
        <button
          type="button"
          class="deleted-banner-btn"
          :disabled="isSubmitting"
          @click="handleRestore"
        >{{ isSubmitting ? '復元中...' : '復元する' }}</button>
      </div>

      <!-- キャンセル済みバナー -->
      <div v-if="isCancelled" class="cancelled-banner">
        <span class="cancelled-banner-icon" aria-hidden="true"><Ban :size="16" :stroke-width="1.75" /></span>
        <span class="cancelled-banner-text">この取引はキャンセル済みです</span>
        <button
          type="button"
          class="cancelled-banner-btn"
          :disabled="isSubmitting"
          @click="handleUncancel"
        >キャンセルを解除</button>
      </div>

      <!-- 複製中バナー -->
      <div v-if="isDuplicate" class="duplicate-banner">
        <span class="duplicate-banner-icon" aria-hidden="true"><Copy :size="16" :stroke-width="1.75" /></span>
        <span class="duplicate-banner-text">取引を複製しました。内容を確認して「追加する」を押すと新しい取引として登録されます</span>
      </div>

      <form
        id="transaction-form"
        class="form"
        :class="{ 'is-flashing': duplicateFlash }"
        @submit.prevent="handleSubmit"
        @animationend.self="duplicateFlash = false"
      >
        <!-- 取引タイプ選択 -->
        <div class="type-toggle">
          <button
            type="button"
            class="type-btn"
            :class="{ active: form.type === 'expense' }"
            @click="form.type = 'expense'"
          >
            支出
          </button>
          <button
            type="button"
            class="type-btn"
            :class="{ active: form.type === 'income' }"
            @click="setType('income')"
          >
            収入
          </button>
        </div>

        <!-- 日付 -->
        <div class="form-group">
          <label class="form-label">日付 <span class="required">*</span></label>
          <div class="date-row">
            <input
              v-model="form.transaction_date"
              type="date"
              class="form-input"
              required
            />
            <button v-if="!isEdit && form.type === 'expense'" type="button" class="btn-receipt-quick" :disabled="receiptScanning" @click="showReceiptPanel = true">
              レシートから読み取り
            </button>
          </div>
          <div v-if="receiptScanning && form.type === 'expense'" class="receipt-quick-status">
            <span class="spinner-small"></span> 読み取り中...
          </div>
          <div v-else-if="receiptQuickScanDone && form.type === 'expense'" class="receipt-quick-status receipt-quick-status--ok">
            <Check :size="16" :stroke-width="2" /> フォームに反映しました
          </div>
          <div v-else-if="receiptScanError && !pendingReceiptFile && form.type === 'expense'" class="receipt-quick-status receipt-quick-status--error">
            <TriangleAlert :size="16" :stroke-width="1.75" /> 読み取りに失敗しました
          </div>
          <p v-if="dateWarning" class="date-warning">{{ dateWarning }}</p>
        </div>

        <!-- 内容 -->
        <div class="form-group desc-autocomplete-group">
          <label class="form-label">内容</label>
          <input
            v-model="form.description"
            type="text"
            class="form-input"
            placeholder="内容を入力"
            maxlength="200"
            autocomplete="off"
            @focus="descInputFocused = true"
            @blur="onDescBlur"
            @keydown="onDescKeydown"
          />
          <ul v-if="showDescDropdown" class="desc-dropdown">
            <li
              v-for="(item, idx) in descCompletions"
              :key="item"
              class="desc-dropdown-item"
              :class="{ 'desc-dropdown-item--active': idx === descActiveIndex }"
              @mousedown.prevent="selectDescCompletion(item)"
            >
              {{ item }}
            </li>
          </ul>
          <!-- 内容欄に金額らしき数値がある場合の警告（金額欄が未入力のときのみ） -->
          <div v-if="amountInDescription" class="desc-amount-warning">
            <span class="desc-amount-warning-text">
              <TriangleAlert :size="14" :stroke-width="1.75" />
              内容に金額を書いていませんか？
            </span>
            <button
              type="button"
              class="desc-amount-warning-btn"
              @click="moveAmountFromDescription"
            >金額欄に移動</button>
          </div>
        </div>

        <!-- 金額入力 -->
        <div class="form-group">
          <label class="form-label">金額 <span class="required">*</span></label>
          <div class="amount-row">
            <div class="amount-input-wrap">
              <span class="currency-symbol">¥</span>
              <input
                ref="amountInputRef"
                v-model.number="form.baseAmount"
                type="number"
                inputmode="numeric"
                :min="form.type === 'income' ? 0 : undefined"
                class="form-input amount-input"
                placeholder="0"
                required
              />
            </div>
            <button type="button" class="calc-toggle-btn" title="電卓" @click="openCalc">
              電卓
            </button>
          </div>

          <!-- ポイント利用額（支出のみ） -->
          <div v-if="form.type === 'expense'" class="point-usage-row">
            <div class="amount-input-wrap point-usage-input-wrap">
              <span class="currency-symbol">¥</span>
              <input
                v-model.number="form.pointUsage"
                type="number"
                inputmode="numeric"
                min="0"
                :max="form.baseAmount"
                class="form-input amount-input point-usage-input"
                placeholder="ポイント利用額や値引額"
              />
            </div>
            <button
              type="button"
              class="calc-toggle-btn"
              :disabled="!form.baseAmount"
              @click="form.pointUsage = form.baseAmount"
            >全額利用</button>
            <button
              type="button"
              class="calc-toggle-btn"
              :disabled="pointUsageFraction === 0"
              @click="form.pointUsage = pointUsageFraction"
            >端数利用</button>
          </div>
          <p v-if="form.type === 'expense' && normalizedPointUsage !== null && normalizedPointUsage > 0" class="point-usage-net">
            取引額 ¥{{ netAmount.toLocaleString() }}
          </p>
        </div>

        <!-- カテゴリ選択（支出のみ） -->
        <div v-if="form.type === 'expense'" class="form-group">
          <label class="form-label">カテゴリ</label>
          <select v-model="form.category_id" class="form-input">
            <option :value="null">なし</option>
            <option
              v-for="cat in recentCategories"
              :key="cat.id"
              :value="cat.id"
            >
              {{ cat.icon ? cat.icon + ' ' : '' }}{{ cat.name }}
            </option>
            <option v-if="recentCategories.length > 0 && otherCategories.length > 0" disabled>───────</option>
            <option
              v-for="cat in otherCategories"
              :key="cat.id"
              :value="cat.id"
            >
              {{ cat.icon ? cat.icon + ' ' : '' }}{{ cat.name }}
            </option>
          </select>
          <!-- 推測チップ -->
          <div v-if="isSuggesting" class="suggest-loading">
            <span class="spinner-small"></span> {{ suggestingLabel }}...
          </div>
          <div v-else-if="suggestCategories.length > 0" class="suggest-chip-row">
            <button
              v-for="s in suggestCategories"
              :key="s.category_id!"
              type="button"
              class="suggest-chip"
              :class="'suggest-' + s.confidence"
              @click="applySuggestCategory(s)"
            >
              <Lightbulb :size="14" :stroke-width="1.75" /> {{ s.category_name }}
            </button>
          </div>
        </div>

        <!-- 支払い方法（支出のみ） -->
        <div v-if="form.type === 'expense'" class="form-group">
          <label class="form-label">支払い方法</label>
          <select
            v-model="form.payment_method_id"
            class="form-input"
          >
            <option value="">なし</option>
            <option
              v-for="method in recentPaymentMethods"
              :key="method.id"
              :value="method.id"
            >
              {{ method.name }}
            </option>
            <option v-if="recentPaymentMethods.length > 0 && otherPaymentMethods.length > 0" disabled>───────</option>
            <option
              v-for="method in otherPaymentMethods"
              :key="method.id"
              :value="method.id"
            >
              {{ method.name }}
            </option>
          </select>
          <!-- 推測チップ（支払い方法） -->
          <div v-if="isSuggesting && suggestPhase === 'embedding'" class="suggest-loading">
            <span class="spinner-small"></span> {{ suggestingLabel }}...
          </div>
          <div v-else-if="suggestPaymentMethods.length > 0" class="suggest-chip-row">
            <button
              v-for="s in suggestPaymentMethods"
              :key="s.payment_method_id!"
              type="button"
              class="suggest-chip"
              :class="'suggest-' + s.confidence"
              @click="applySuggestPaymentMethod(s)"
            >
              <Lightbulb :size="14" :stroke-width="1.75" /> {{ s.payment_method_name }}
            </button>
          </div>
        </div>

        <!-- 引き落とし予定月（クレカ選択時） -->
        <div v-if="isSelectedCreditCard" class="form-group">
          <label class="form-label">引き落とし予定月</label>
          <div class="settlement-date-row">
            <input
              v-model="form.override_year_month"
              type="month"
              class="form-input"
            />
            <button
              type="button"
              class="month-shift-btn"
              :disabled="!form.override_year_month"
              @click="shiftSettlementMonth(-1)"
            >前月</button>
            <button
              type="button"
              class="month-shift-btn"
              :disabled="!form.override_year_month"
              @click="shiftSettlementMonth(1)"
            >翌月</button>
            <button type="button" class="auto-calc-btn" @click="resetSettlementMonth">
              自動算出
            </button>
          </div>
          <p v-if="settlementCalcLoading" class="form-hint">算出中…</p>
          <p v-else-if="!form.override_year_month" class="form-hint form-hint-warn">支払い方法の締め日設定が未登録のため算出できません</p>
          <p v-if="settlementReconciled" class="form-hint form-hint-warn">
            この引き落とし予定月のカード集計は既に照合済みです。取引を追加・変更すると集計にズレが生じる可能性があります。
          </p>
        </div>

        <!-- 金額確定状況 -->
        <div class="form-group">
          <label class="form-label">金額の確定状況</label>
          <div class="status-toggle">
            <button
              type="button"
              class="status-btn"
              :class="{ active: form.status === 'confirmed' }"
              @click="form.status = 'confirmed'"
            >
              <Check :size="16" :stroke-width="2" /> 確定済み
            </button>
            <button
              type="button"
              class="status-btn status-btn-pending"
              :class="{ active: form.status === 'pending' }"
              @click="form.status = 'pending'"
            >
              <TriangleAlert :size="16" :stroke-width="1.75" /> 未確定
            </button>
          </div>
          <p v-if="form.status === 'pending'" class="form-hint">
            電気・ガス代など概算で登録。請求確定後に金額を更新してください。
          </p>
        </div>

        <!-- レシート写真（支出のみ） -->
        <div v-if="form.type === 'expense'" class="form-group">
          <label class="form-label">レシート写真</label>

          <!-- 新規モード: ファイル未選択 → 撮影/選択ボタン -->
          <div v-if="!isEdit && !pendingReceiptFile" class="receipt-upload-area">
            <label class="receipt-upload-btn">
              <Camera :size="16" :stroke-width="1.75" /> 撮影する
              <input
                type="file"
                accept="image/jpeg,image/png,image/gif,image/webp"
                capture="environment"
                class="receipt-file-input"
                @change="handleReceiptSelect"
              />
            </label>
            <label class="receipt-upload-btn">
              <Image :size="16" :stroke-width="1.75" /> 画像/PDF を選択
              <input
                type="file"
                accept="image/jpeg,image/png,image/gif,image/webp,application/pdf,.pdf"
                class="receipt-file-input"
                @change="handleReceiptSelect"
              />
            </label>
          </div>

          <!-- 新規モード: ファイル選択済み -->
          <div v-if="!isEdit && pendingReceiptFile" class="receipt-preview">
            <div v-if="receiptImageExpanded && pendingReceiptPreviewUrl" class="receipt-image-overlay" @click="receiptImageExpanded = false">
              <img :src="pendingReceiptPreviewUrl" alt="レシート（拡大）" class="receipt-image-full" />
            </div>

            <!-- 上段: 画像/PDF + 3ボタン -->
            <div class="receipt-top">
              <div class="receipt-image-wrap">
                <img
                  v-if="pendingReceiptPreviewUrl"
                  :src="pendingReceiptPreviewUrl"
                  alt="レシート"
                  class="receipt-thumb"
                  @click="receiptImageExpanded = !receiptImageExpanded"
                />
                <div v-else class="receipt-thumb receipt-thumb--pdf">
                  <span class="pdf-icon" aria-hidden="true"><FileText :size="24" :stroke-width="1.5" /></span>
                  <span class="pdf-filename">{{ pendingReceiptFile?.name || 'receipt.pdf' }}</span>
                </div>
              </div>
              <div class="receipt-actions-grid receipt-actions-grid--3">
                <label class="btn-receipt-action">
                  <Camera :size="16" :stroke-width="1.75" /> 再撮影
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/gif,image/webp"
                    capture="environment"
                    class="receipt-file-input"
                    @change="handleReceiptSelect"
                  />
                </label>
                <label class="btn-receipt-action">
                  <Image :size="16" :stroke-width="1.75" /> 再選択
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/gif,image/webp,application/pdf,.pdf"
                    class="receipt-file-input"
                    @change="handleReceiptSelect"
                  />
                </label>
                <button type="button" class="btn-receipt-action btn-receipt-delete" @click="clearPendingReceipt">
                  <Trash2 :size="16" :stroke-width="1.75" /> 削除
                </button>
              </div>
            </div>

          </div>

          <!-- 編集モード: レシートなし → 撮影/選択ボタン -->
          <div v-if="isEdit && !receiptData && !receiptUploading" class="receipt-upload-area">
            <label class="receipt-upload-btn">
              <Camera :size="16" :stroke-width="1.75" /> 撮影する
              <input
                type="file"
                accept="image/jpeg,image/png,image/gif,image/webp"
                capture="environment"
                class="receipt-file-input"
                @change="handleReceiptUpload"
              />
            </label>
            <label class="receipt-upload-btn">
              <Image :size="16" :stroke-width="1.75" /> 画像/PDF を選択
              <input
                type="file"
                accept="image/jpeg,image/png,image/gif,image/webp,application/pdf,.pdf"
                class="receipt-file-input"
                @change="handleReceiptUpload"
              />
            </label>
          </div>

          <!-- アップロード中 -->
          <div v-if="receiptUploading" class="receipt-loading">
            アップロード中...
          </div>

          <!-- 編集モード: レシートあり → プレビュー + アイテム一覧 -->
          <div v-if="isEdit && receiptData && !receiptUploading" class="receipt-preview">
            <!-- 拡大表示（画像のみ） -->
            <div v-if="receiptImageExpanded && !isPdfMime(receiptData.mime_type)" class="receipt-image-overlay" @click="receiptImageExpanded = false">
              <img :src="receiptImageFullUrl" alt="レシート（拡大）" class="receipt-image-full" />
            </div>

            <!-- 上段: 画像 + 2×2ボタン -->
            <div class="receipt-top">
              <div class="receipt-image-wrap">
                <!-- PDF: クリックで新タブ表示 -->
                <a
                  v-if="isPdfMime(receiptData.mime_type)"
                  :href="receiptPdfUrl"
                  target="_blank"
                  rel="noopener"
                  class="receipt-thumb-link"
                  title="PDFを開く"
                >
                  <img :src="receiptImageUrl" alt="レシート（PDF 1ページ目）" class="receipt-thumb" />
                </a>
                <!-- 画像: クリックでオーバーレイ拡大 -->
                <img
                  v-else
                  :src="receiptImageUrl"
                  alt="レシート"
                  class="receipt-thumb"
                  @click="receiptImageExpanded = !receiptImageExpanded"
                />
              </div>
              <div class="receipt-actions-grid">
                <label class="btn-receipt-action">
                  <Camera :size="16" :stroke-width="1.75" /> 再撮影
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/gif,image/webp"
                    capture="environment"
                    class="receipt-file-input"
                    @change="handleReceiptUpload"
                  />
                </label>
                <label class="btn-receipt-action">
                  <Image :size="16" :stroke-width="1.75" /> 再選択
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/gif,image/webp,application/pdf,.pdf"
                    class="receipt-file-input"
                    @change="handleReceiptUpload"
                  />
                </label>
                <button
                  type="button"
                  class="btn-receipt-action"
                  :disabled="receiptReparsing || receiptData.ocr_status === 'pending' || receiptData.ocr_status === 'processing'"
                  @click="handleReparseReceipt"
                >
                  <RefreshCw :size="16" :stroke-width="1.75" /> 再OCR
                </button>
                <button type="button" class="btn-receipt-action btn-receipt-delete" @click="handleDeleteReceipt">
                  <Trash2 :size="16" :stroke-width="1.75" /> 削除
                </button>
              </div>
            </div>

            <!-- 下段: OCRステータス・商品一覧 -->
            <div v-if="receiptData.ocr_status === 'pending' || receiptData.ocr_status === 'processing'" class="receipt-ocr-status">
              <Settings :size="16" :stroke-width="1.75" /> 読み取り中...
            </div>
            <div v-else-if="receiptData.ocr_status === 'error'" class="receipt-ocr-error">
              <TriangleAlert :size="16" :stroke-width="1.75" /> 読み取りに失敗しました{{ receiptData.ocr_error ? `（${receiptData.ocr_error}）` : '' }}
            </div>
            <div v-else-if="receiptData.items.length" class="receipt-items-list">
              <template v-for="item in receiptData.items" :key="item.id">
                <span class="receipt-item-name">{{ item.name }}</span>
                <span class="receipt-item-amount">¥{{ item.amount.toLocaleString() }}</span>
                <span class="receipt-item-unit">
                  <template v-if="item.unit_price != null && item.quantity != null">（¥{{ item.unit_price.toLocaleString() }}×{{ item.quantity }}）</template>
                </span>
              </template>
              <p v-if="receiptData.ocr_model" class="receipt-ocr-model">
                読み取りモデル: {{ receiptData.ocr_model }}
              </p>
            </div>
          </div>

          <!-- レシートエラー -->
          <p v-if="receiptError" class="error-msg">{{ receiptError }}</p>
        </div>

        <!-- エラーメッセージ -->
        <p v-if="errorMessage" class="error-msg">{{ errorMessage }}</p>

        <!-- 送信ボタン -->
        <div class="form-actions">
          <button type="button" class="btn btn-cancel" @click="requestClose">
            キャンセル
          </button>
          <button
            type="submit"
            class="btn btn-submit"
            :disabled="isSubmitting || isDeleted"
          >
            {{ isSubmitting ? '保存中...' : isEdit ? '更新する' : '追加する' }}
          </button>
        </div>

      </form>
    </div>

    <!-- レシート撮影 選択パネル（新規登録のみ） -->
    <transition name="action-panel">
      <div v-if="showReceiptPanel" class="action-panel-overlay" @click.self="showReceiptPanel = false">
        <div class="action-panel">
          <p class="action-panel-title">レシート写真を追加</p>

          <label class="action-option option-cancel">
            <span class="option-icon" aria-hidden="true"><Camera :size="20" :stroke-width="1.75" /></span>
            <span class="option-body">
              <span class="option-title">撮影する</span>
              <span class="option-desc">カメラを起動してレシートを撮影します</span>
            </span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/gif,image/webp"
              capture="environment"
              class="receipt-file-input"
              @change="handleReceiptSelectFromPanel"
            />
          </label>

          <label class="action-option option-uncancel">
            <span class="option-icon" aria-hidden="true"><Image :size="20" :stroke-width="1.75" /></span>
            <span class="option-body">
              <span class="option-title">ライブラリから選択</span>
              <span class="option-desc">写真アプリから選択します</span>
            </span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/gif,image/webp,application/pdf,.pdf"
              class="receipt-file-input"
              @change="handleReceiptSelectFromPanel"
            />
          </label>

          <button type="button" class="action-panel-back" @click="showReceiptPanel = false">戻る</button>
        </div>
      </div>
    </transition>

    <!-- 削除・取引キャンセル 選択パネル -->
    <transition name="action-panel">
      <div v-if="showActionPanel" class="action-panel-overlay" @click.self="showActionPanel = false">
        <div class="action-panel">
          <p class="action-panel-title">この取引をどうしますか？</p>

          <!-- 取引キャンセル / 取引キャンセルを解除 -->
          <button
            type="button"
            class="action-option"
            :class="isCancelled ? 'option-uncancel' : 'option-cancel'"
            :disabled="isSubmitting"
            @click="isCancelled ? handleUncancel() : handleCancel()"
          >
            <span class="option-icon" aria-hidden="true">
              <Undo2 v-if="isCancelled" :size="20" :stroke-width="1.75" />
              <Ban v-else :size="20" :stroke-width="1.75" />
            </span>
            <span class="option-body">
              <span class="option-title">{{ isCancelled ? '取引キャンセルを解除' : '取引キャンセル' }}</span>
              <span class="option-desc">
                {{ isCancelled
                  ? 'キャンセル状態を解除し、残高の計算に含めます。'
                  : '一覧に残したまま残高の計算から除外します。返品・予約キャンセルなどに使用します。' }}
              </span>
            </span>
          </button>

          <!-- 削除 -->
          <button
            type="button"
            class="action-option option-delete"
            :disabled="isSubmitting"
            @click="handleDelete"
          >
            <span class="option-icon" aria-hidden="true"><Trash2 :size="20" :stroke-width="1.75" /></span>
            <span class="option-body">
              <span class="option-title">削除</span>
              <span class="option-desc">取引を一覧から削除します。直後なら「元に戻す」で取り消せます。</span>
            </span>
          </button>

          <button type="button" class="action-panel-back" @click="showActionPanel = false">戻る</button>
        </div>
      </div>
    </transition>

    <!-- スクロールインジケーター -->
    <div v-if="showScrollHint && !showActionPanel && !showReceiptPanel" class="scroll-hint" @click="scrollDown">
      <svg class="scroll-hint-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="6 9 12 15 18 9" />
      </svg>
    </div>
    </div>

    <!-- 電卓モーダル -->
    <div v-if="showCalc" class="calc-modal-overlay">
      <div class="calc-modal">
        <div class="calc-header">
          <span class="calc-title">電卓</span>
          <button type="button" class="calc-close" aria-label="閉じる" @click="showCalc = false"><X :size="16" :stroke-width="1.75" /></button>
        </div>
        <div class="calc-expr">{{ calcExpr }}</div>
        <div class="calc-display">{{ calcDisplayText }}</div>
        <div class="calc-grid">
          <!-- Row 1: AC ×1.10 ×1.08 ÷ -->
          <button type="button" class="calc-btn func" @click="calcClear">AC</button>
          <button type="button" class="calc-btn tax" @click="calcApplyTax(1.10)">×1.10</button>
          <button type="button" class="calc-btn tax" @click="calcApplyTax(1.08)">×1.08</button>
          <button type="button" class="calc-btn op" @click="calcOp('÷')">÷</button>

          <!-- Row 2: 7 8 9 × -->
          <button type="button" class="calc-btn" @click="calcInputDigit('7')">7</button>
          <button type="button" class="calc-btn" @click="calcInputDigit('8')">8</button>
          <button type="button" class="calc-btn" @click="calcInputDigit('9')">9</button>
          <button type="button" class="calc-btn op" @click="calcOp('×')">×</button>

          <!-- Row 3: 4 5 6 − -->
          <button type="button" class="calc-btn" @click="calcInputDigit('4')">4</button>
          <button type="button" class="calc-btn" @click="calcInputDigit('5')">5</button>
          <button type="button" class="calc-btn" @click="calcInputDigit('6')">6</button>
          <button type="button" class="calc-btn op" @click="calcOp('−')">−</button>

          <!-- Row 4: 1 2 3 + -->
          <button type="button" class="calc-btn" @click="calcInputDigit('1')">1</button>
          <button type="button" class="calc-btn" @click="calcInputDigit('2')">2</button>
          <button type="button" class="calc-btn" @click="calcInputDigit('3')">3</button>
          <button type="button" class="calc-btn op" @click="calcOp('+')">+</button>

          <!-- Row 5: 0 00 ⌫ = -->
          <button type="button" class="calc-btn" @click="calcInputDigit('0')">0</button>
          <button type="button" class="calc-btn" @click="calcInputDigit('00')">00</button>
          <button type="button" class="calc-btn func" @click="calcBackspace">⌫</button>
          <button type="button" class="calc-btn op" @click="calcEquals">=</button>
        </div>
        <button type="button" class="calc-apply-btn" @click="applyCalcResult">
          金額に反映する
        </button>
      </div>
    </div>
  </div>

  <!-- ドキュメントクロッパー -->
  <DocumentCropper
    v-if="showDocumentCropper && cropperSourceFile"
    :image-file="cropperSourceFile"
    :account-id="accountStore.currentAccountId || ''"
    @crop="handleCropDone"
    @cancel="handleCropCancel"
    @abort="handleCropAbort"
  />
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import {
  Ban,
  Camera,
  Check,
  Copy,
  FileText,
  Image,
  Lightbulb,
  RefreshCw,
  Settings,
  Trash2,
  TriangleAlert,
  Undo2,
  X,
} from '@lucide/vue'
import { useMasterStore } from '@/stores/master'
import { useTransactionStore } from '@/stores/transactions'
import { useAccountStore } from '@/stores/account'
import { cancelTransaction, descriptionCompletions, getFrequentlyUsed, restoreTransaction, suggestCategory, uncancelTransaction } from '@/api/transactions'
import { deleteReceipt, getReceipt, getReceiptImageUrl, quickScanReceipt, reparseReceipt, uploadReceipt } from '@/api/receipts'
import type { SuggestResultItem } from '@/api/transactions'
import { calculateSettlement, listSettlements } from '@/api/settlements'
import { useConfirm } from '@/stores/confirm'
import { useToast } from '@/stores/toast'
import type { ReceiptImageResponse, ReceiptQuickScanResponse, TransactionResponse, TransactionType } from '@/types'
import { resizeImageFile } from '@/utils/imageResize'
import { pushBackGuard } from '@/utils/backButtonGuard'
import { addMonths, formatMonth } from '@/utils/format'
import { detectAmountInDescription } from '@/utils/detectAmountInDescription'
import DocumentCropper from '@/components/receipt/DocumentCropper.vue'
import { useScrollLock } from '@/composables/useScrollLock'

const confirm = useConfirm()
const toast = useToast()

// モーダル表示中は背景(取引一覧)のスクロールをロックする
useScrollLock(ref(true))

// --- スクロールインジケーター ---
const modalContentRef = ref<HTMLElement | null>(null)
const showScrollHint = ref(false)

function checkScrollable(): void {
  const el = modalContentRef.value
  if (!el) return
  showScrollHint.value = el.scrollHeight - el.scrollTop - el.clientHeight > 20
}

function onModalScroll(): void {
  checkScrollable()
}

function scrollDown(): void {
  modalContentRef.value?.scrollBy({ top: 200, behavior: 'smooth' })
}

// --- 電卓 ---
const showCalc = ref(false)
const calcDisplay = ref('0')
const calcPrevValue = ref<number | null>(null)
const calcOperator = ref<string | null>(null)
const calcWaitingForOperand = ref(false)
const calcExpr = ref('')

const calcDisplayText = computed(() => {
  const n = parseInt(calcDisplay.value, 10)
  return isNaN(n) ? '0' : n.toLocaleString('ja-JP')
})

function openCalc(): void {
  calcClear()
  if (form.baseAmount > 0) calcDisplay.value = String(form.baseAmount)
  showCalc.value = true
}

function calcInputDigit(chars: string): void {
  if (calcWaitingForOperand.value) {
    calcDisplay.value = '0'
    calcWaitingForOperand.value = false
  }
  if (calcDisplay.value === '0') {
    const n = parseInt(chars, 10)
    if (!isNaN(n) && n !== 0) calcDisplay.value = String(n)
  } else {
    if (calcDisplay.value.length + chars.length <= 12) {
      calcDisplay.value += chars
    }
  }
}

function calcOp(op: string): void {
  const current = parseInt(calcDisplay.value, 10) || 0
  if (calcPrevValue.value !== null && calcOperator.value && !calcWaitingForOperand.value) {
    const result = calcCompute(calcPrevValue.value, current, calcOperator.value)
    calcDisplay.value = String(result)
    calcPrevValue.value = result
    calcExpr.value = `${result.toLocaleString('ja-JP')} ${op}`
  } else {
    calcPrevValue.value = current
    calcExpr.value = `${current.toLocaleString('ja-JP')} ${op}`
  }
  calcOperator.value = op
  calcWaitingForOperand.value = true
}

function calcCompute(a: number, b: number, op: string): number {
  switch (op) {
    case '+': return a + b
    case '−': return a - b
    case '×': return a * b
    case '÷': return b !== 0 ? Math.round(a / b) : 0
    default: return b
  }
}

function calcEquals(): void {
  const current = parseInt(calcDisplay.value, 10) || 0
  if (calcPrevValue.value !== null && calcOperator.value) {
    const result = calcCompute(calcPrevValue.value, current, calcOperator.value)
    calcDisplay.value = String(result)
    calcExpr.value = ''
    calcPrevValue.value = null
    calcOperator.value = null
    calcWaitingForOperand.value = false
  }
}

function calcClear(): void {
  calcDisplay.value = '0'
  calcPrevValue.value = null
  calcOperator.value = null
  calcWaitingForOperand.value = false
  calcExpr.value = ''
}

function calcBackspace(): void {
  if (calcWaitingForOperand.value) return
  calcDisplay.value = calcDisplay.value.length > 1 ? calcDisplay.value.slice(0, -1) : '0'
}

function calcApplyTax(rate: number): void {
  const current = parseInt(calcDisplay.value, 10) || 0
  if (calcPrevValue.value !== null && calcOperator.value && !calcWaitingForOperand.value) {
    const intermediate = calcCompute(calcPrevValue.value, current, calcOperator.value)
    calcDisplay.value = String(Math.round(intermediate * rate))
    calcPrevValue.value = null
    calcOperator.value = null
  } else {
    calcDisplay.value = String(Math.round(current * rate))
  }
  calcExpr.value = ''
  calcWaitingForOperand.value = false
}

function applyCalcResult(): void {
  const val = parseInt(calcDisplay.value, 10)
  if (!isNaN(val) && val > 0) form.baseAmount = val
  showCalc.value = false
}

const props = defineProps<{
  transaction?: TransactionResponse | null
  /** 新規追加時にあらかじめ添付しておくレシート（カード明細取り込み画面でレシートと判定された場合など） */
  initialReceiptFile?: File | null
}>()

const emit = defineEmits<{
  close: []
  saved: [transaction: TransactionResponse]
  deleted: []
  restored: []
  'cancel-changed': []
}>()

const masterStore = useMasterStore()
const transactionStore = useTransactionStore()
const accountStore = useAccountStore()

let releaseBackGuard: (() => void) | null = null

/**
 * 複製ボタンで編集中の取引を新規追加に切り替えたか。
 * 複製はフォーム内で完結させ、呼び出し元の画面ごとに対応しなくても動くようにしている。
 */
const isDuplicate = ref(false)
/** 編集対象の取引（複製に切り替えた後は新規追加扱いなので null） */
const transaction = computed(() => (isDuplicate.value ? null : props.transaction ?? null))
const isEdit = computed(() => !!transaction.value)
const isCancelled = computed(() => !!transaction.value?.cancelled_at)
const isDeleted = computed(() => !!transaction.value?.deleted_at)
const isSubmitting = ref(false)
const errorMessage = ref('')
const showActionPanel = ref(false)
const showReceiptPanel = ref(false)

// 最近よく使われた支払い方法・カテゴリ
const frequentPaymentMethodIds = ref<string[]>([])
const frequentCategoryIds = ref<string[]>([])

onMounted(async () => {
  releaseBackGuard = pushBackGuard(onBackPressed)

  nextTick(() => checkScrollable())
  if (props.initialReceiptFile && !isEdit.value) {
    void attachInitialReceipt(props.initialReceiptFile)
  }
  if (accountStore.currentAccountId) {
    try {
      const data = await getFrequentlyUsed(accountStore.currentAccountId)
      frequentPaymentMethodIds.value = data.payment_method_ids
      frequentCategoryIds.value = data.category_ids
    } catch {
      // 取得失敗時は通常表示
    }
  }
})

// --- 自動推測チップ ---
const suggestResults = ref<SuggestResultItem[]>([])
const isSuggesting = ref(false)
const suggestPhase = ref<'embedding' | 'llm'>('embedding')
const suggestingLabel = ref('推測中...')
let _suggestAbortController: AbortController | null = null
let _suggestTimer: ReturnType<typeof setTimeout> | null = null
const SUGGEST_DEBOUNCE_MS = 500

/** suggestResults からカテゴリ候補を重複排除して抽出（ID・名称どちらも重複除去） */
const suggestCategories = computed(() => {
  const seenIds = new Set<string>()
  const seenNames = new Set<string>()
  return suggestResults.value.filter((r) => {
    if (!r.category_id || seenIds.has(r.category_id)) return false
    if (r.category_name && seenNames.has(r.category_name)) return false
    seenIds.add(r.category_id)
    if (r.category_name) seenNames.add(r.category_name)
    return true
  })
})

/** suggestResults から支払方法候補を重複排除して抽出（ID・名称どちらも重複除去） */
const suggestPaymentMethods = computed(() => {
  const seenIds = new Set<string>()
  const seenNames = new Set<string>()
  return suggestResults.value.filter((r) => {
    if (!r.payment_method_id || seenIds.has(r.payment_method_id)) return false
    if (r.payment_method_name && seenNames.has(r.payment_method_name)) return false
    seenIds.add(r.payment_method_id)
    if (r.payment_method_name) seenNames.add(r.payment_method_name)
    return true
  })
})

/** 進行中のサジェストリクエストとdebounceをすべて停止する */
function cancelSuggest(): void {
  if (_suggestTimer !== null) {
    clearTimeout(_suggestTimer)
    _suggestTimer = null
  }
  _suggestAbortController?.abort()
  _suggestAbortController = null
  isSuggesting.value = false
}

/** カテゴリチップを適用し、全カテゴリ候補を非表示にする */
function applySuggestCategory(s: SuggestResultItem) {
  cancelSuggest()
  form.category_id = s.category_id
  suggestResults.value = suggestResults.value.map((r) => ({ ...r, category_id: null, category_name: null }))
}

/** 支払方法チップを適用し、全支払方法候補を非表示にする */
function applySuggestPaymentMethod(s: SuggestResultItem) {
  cancelSuggest()
  form.payment_method_id = s.payment_method_id
  suggestResults.value = suggestResults.value.map((r) => ({ ...r, payment_method_id: null, payment_method_name: null }))
}

async function _runSuggest(desc: string): Promise<void> {
  // 前のリクエストをキャンセル
  _suggestAbortController?.abort()
  _suggestAbortController = new AbortController()
  const { signal } = _suggestAbortController

  const accountId = accountStore.currentAccountId
  if (!accountId || !desc || desc.length < 2 || form.type !== 'expense') {
    suggestResults.value = []
    return
  }
  isSuggesting.value = true
  suggestPhase.value = 'embedding'
  suggestingLabel.value = '類似取引から推測中'
  try {
    // Phase 1: テキストマッチ + Embedding
    const results1 = await suggestCategory(accountId, desc, 'expense', signal, 'text_and_embedding')
    if (results1.length > 0) {
      suggestResults.value = results1
      return
    }
    // Phase 2: LLM（カテゴリのみ）― 前の結果をクリア
    suggestResults.value = []
    suggestPhase.value = 'llm'
    suggestingLabel.value = 'LLMで推測中'
    const results2 = await suggestCategory(accountId, desc, 'expense', signal, 'llm')
    suggestResults.value = results2
  } catch (err) {
    // AbortError はキャンセルなので無視
    if (err instanceof Error && err.name !== 'AbortError' && err.name !== 'CanceledError') {
      suggestResults.value = []
    }
  } finally {
    // abort済み（後続の _runSuggest に上書きされた）インスタンスは isSuggesting を変更しない
    if (!signal.aborted) {
      isSuggesting.value = false
    }
  }
}

function debouncedSuggest(desc: string): void {
  if (_suggestTimer !== null) clearTimeout(_suggestTimer)
  _suggestTimer = setTimeout(() => {
    _suggestTimer = null
    _runSuggest(desc)
  }, SUGGEST_DEBOUNCE_MS)
}

const activePaymentMethods = computed(() =>
  masterStore.paymentMethods.filter((m) => m.is_active),
)

const recentPaymentMethods = computed(() =>
  frequentPaymentMethodIds.value
    .map((id) => activePaymentMethods.value.find((m) => m.id === id))
    .filter((m) => m != null),
)

const otherPaymentMethods = computed(() => {
  const recentIds = new Set(frequentPaymentMethodIds.value)
  return activePaymentMethods.value.filter((m) => !recentIds.has(m.id))
})

const recentCategories = computed(() =>
  frequentCategoryIds.value
    .map((id) => masterStore.categories.find((c) => c.id === id))
    .filter((c) => c != null),
)

const otherCategories = computed(() => {
  const recentIds = new Set(frequentCategoryIds.value)
  return masterStore.categories.filter((c) => !recentIds.has(c.id))
})

/** 今日の日付（YYYY-MM-DD）: ローカルタイムゾーン基準 */
function today(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

// 初期値ソース: 編集時はtransaction
const _src = props.transaction ?? null
const _existingPointUsage = _src?.point_usage ?? null
const _existingAmount = _src?.amount ?? 0

const form = reactive({
  type: (_src?.type ?? 'expense') as TransactionType,
  // baseAmount: フォーム上の「元の金額」（= 実質額 + ポイント利用額）
  baseAmount: _existingAmount + (_existingPointUsage ?? 0),
  pointUsage: _existingPointUsage as number | null,
  category_id: _src?.category_id ?? null as string | null,
  description: _src?.description ?? '',
  transaction_date: _src?.transaction_date ?? today(),
  payment_method_id: _src?.payment_method_id ?? null as string | null,
  status: _src?.status ?? 'confirmed' as 'confirmed' | 'pending',
  override_year_month: transaction.value?.settlement_year_month ?? null as string | null,
})

/**
 * 未保存判定用のスナップショット。
 * 新規登録時の引き落とし予定月は自動算出で変わるため比較対象から外す。
 */
function formSnapshot(): string {
  const { override_year_month, ...rest } = form
  return JSON.stringify(isEdit.value ? { ...rest, override_year_month } : rest)
}
const initialSnapshot = formSnapshot()

/** 入力内容が初期状態から変わっているか */
const isDirty = computed(() =>
  formSnapshot() !== initialSnapshot || pendingReceiptFile.value !== null,
)

/** 未保存の入力がある場合に破棄してよいか確認する（入力がなければ常に true） */
async function confirmDiscard(): Promise<boolean> {
  if (!isDirty.value || isSubmitting.value) return true
  return confirm('入力中の内容は保存されていません。\n破棄して閉じますか？', {
    dangerous: true,
    confirmLabel: '破棄して閉じる',
    cancelLabel: '編集を続ける',
  })
}

async function requestClose(): Promise<void> {
  if (await confirmDiscard()) emit('close')
}

/** スマホの「戻る」操作。破棄を取りやめた場合はガードを積み直す */
async function onBackPressed(): Promise<void> {
  if (await confirmDiscard()) {
    emit('close')
  } else {
    releaseBackGuard = pushBackGuard(onBackPressed)
  }
}

/**
 * 正規化したポイント利用額。
 * v-model.number は入力欄を空にすると空文字になるため、数値でない値と 0 は未入力（null）として扱う。
 */
const normalizedPointUsage = computed<number | null>(() => {
  const value: unknown = form.pointUsage
  return typeof value === 'number' && Number.isFinite(value) && value !== 0 ? value : null
})

/** 実質支払額（送信・表示用） */
const netAmount = computed(() => form.baseAmount - (normalizedPointUsage.value ?? 0))

/** ポイント利用額の端数（100円未満） */
const pointUsageFraction = computed(() => form.baseAmount % 100)

/** 日付が今日から±3ヶ月以上離れている場合に警告メッセージを返す */
const dateWarning = computed((): string => {
  if (!form.transaction_date) return ''
  const d = new Date(form.transaction_date)
  const now = new Date()
  // 今日から±3ヶ月の境界を計算
  const minDate = new Date(now.getFullYear(), now.getMonth() - 3, now.getDate())
  const maxDate = new Date(now.getFullYear(), now.getMonth() + 3, now.getDate())
  if (d < minDate || d > maxDate) {
    const year = d.getFullYear()
    const month = d.getMonth() + 1
    return `${year}年${month}月は現在から離れた日付です。間違いないですか？`
  }
  return ''
})

const isSelectedCreditCard = computed(() => {
  if (!form.payment_method_id) return false
  const method = masterStore.paymentMethods.find((m) => m.id === form.payment_method_id)
  return method?.type === 'credit_card'
})

/** クレカ選択時に自動算出される引き落とし予定月（YYYY-MM）*/
const calculatedSettlementMonth = ref<string | null>(null)
const settlementCalcLoading = ref(false)
/** 編集時に支払い方法が変更されたかを追跡 */
const paymentMethodChanged = ref(false)

let settlementDebounceTimer: ReturnType<typeof setTimeout> | null = null

watch(
  () => [isSelectedCreditCard.value, form.payment_method_id, form.transaction_date] as const,
  ([isCreditCard, pmId, txDate], oldVal) => {
    if (!isCreditCard || !pmId || !txDate) {
      calculatedSettlementMonth.value = null
      settlementCalcLoading.value = false
      return
    }
    // 支払い方法が変更された場合にフラグを立てる（初回呼び出しは除く）
    if (oldVal && oldVal[1] !== pmId) {
      paymentMethodChanged.value = true
    }
    settlementCalcLoading.value = true
    if (settlementDebounceTimer) clearTimeout(settlementDebounceTimer)
    settlementDebounceTimer = setTimeout(async () => {
      try {
        const result = await calculateSettlement(accountStore.currentAccountId!, {
          transaction_date: txDate,
          payment_method_id: pmId,
        })
        calculatedSettlementMonth.value = result.settlement_month
      } catch {
        calculatedSettlementMonth.value = null
      } finally {
        settlementCalcLoading.value = false
      }
    }, 300)
  },
  { immediate: true },
)

/** 自動算出値で引き落とし予定月をリセットする */
function resetSettlementMonth(): void {
  form.override_year_month = calculatedSettlementMonth.value
}

/** 引き落とし予定月を前後にずらす */
function shiftSettlementMonth(delta: number): void {
  if (!form.override_year_month) return
  form.override_year_month = addMonths(form.override_year_month, delta)
}

/** 支払い方法・引き落とし予定月を指定してカード集計が既に照合済みかどうかを判定する */
async function checkSettlementReconciled(paymentMethodId: string, yearMonth: string): Promise<boolean> {
  try {
    const groups = await listSettlements(accountStore.currentAccountId!, {
      card_id: paymentMethodId,
      month: yearMonth,
      reconciled: true,
    })
    return groups.some((g) => g.year_month === yearMonth)
  } catch {
    return false
  }
}

/** 選択中の引き落とし予定月のカード集計が既に照合済みかどうか */
const settlementReconciled = ref(false)
let reconciledCheckTimer: ReturnType<typeof setTimeout> | null = null

watch(
  () => [isSelectedCreditCard.value, form.payment_method_id, form.override_year_month] as const,
  ([isCreditCard, pmId, yearMonth]) => {
    if (reconciledCheckTimer) clearTimeout(reconciledCheckTimer)
    if (!isCreditCard || !pmId || !yearMonth) {
      settlementReconciled.value = false
      return
    }
    reconciledCheckTimer = setTimeout(async () => {
      settlementReconciled.value = await checkSettlementReconciled(pmId, yearMonth)
    }, 300)
  },
  { immediate: true },
)

/** 編集対象取引の「更新前」の引き落とし予定月がクレカ集計対象かどうか */
const originalSettlementInfo = computed(() => {
  const tx = transaction.value
  if (!tx || !tx.payment_method_id || !tx.settlement_year_month) return null
  const method = masterStore.paymentMethods.find((m) => m.id === tx.payment_method_id)
  if (method?.type !== 'credit_card') return null
  return { paymentMethodId: tx.payment_method_id, yearMonth: tx.settlement_year_month }
})

/**
 * 追加・更新・削除の実行前に、対象のカード集計が既に照合済みの場合は確認ダイアログを表示する。
 * 更新時は「更新前」「更新後」それぞれの引き落とし予定月を個別に判定し、状況に応じた警告文を組み立てる。
 */
async function confirmReconciledIfNeeded(action: 'create' | 'update' | 'delete'): Promise<boolean> {
  if (action === 'create') {
    if (!isSelectedCreditCard.value || !form.override_year_month) return true
    if (!settlementReconciled.value) return true
    return confirm(
      `引き落とし予定月（${formatMonth(form.override_year_month)}）のカード集計は既に照合済みです。\nこの状態で取引を追加すると集計にズレが生じます。\n続行しますか？`,
      { dangerous: true, confirmLabel: '続行', reverseButtons: true },
    )
  }

  if (action === 'delete') {
    const before = originalSettlementInfo.value
    if (!before) return true
    const beforeReconciled = await checkSettlementReconciled(before.paymentMethodId, before.yearMonth)
    if (!beforeReconciled) return true
    return confirm(
      `この取引の引き落とし予定月（${formatMonth(before.yearMonth)}）のカード集計は既に照合済みです。\nこの状態で削除・取引キャンセルを行うと集計にズレが生じます。\n続行しますか？`,
      { dangerous: true, confirmLabel: '続行', reverseButtons: true },
    )
  }

  // 更新
  const before = originalSettlementInfo.value
  const beforeReconciled = before ? await checkSettlementReconciled(before.paymentMethodId, before.yearMonth) : false

  const afterApplicable = isSelectedCreditCard.value && !!form.override_year_month
  const after = afterApplicable ? { paymentMethodId: form.payment_method_id as string, yearMonth: form.override_year_month as string } : null
  const afterReconciled = afterApplicable && settlementReconciled.value

  if (!beforeReconciled && !afterReconciled) return true

  const sameTarget =
    before && after && before.paymentMethodId === after.paymentMethodId && before.yearMonth === after.yearMonth

  let message: string
  if (sameTarget) {
    message = `この取引の引き落とし予定月（${formatMonth(before!.yearMonth)}）のカード集計は既に照合済みです。\nこの状態で更新すると集計にズレが生じます。\n続行しますか？`
  } else if (beforeReconciled && afterReconciled) {
    message = `更新前の引き落とし予定月（${formatMonth(before!.yearMonth)}）と更新後の引き落とし予定月（${formatMonth(after!.yearMonth)}）のカード集計がそれぞれ既に照合済みです。\nこの状態で更新すると両方の集計にズレが生じます。\n続行しますか？`
  } else if (beforeReconciled) {
    message = `更新前の引き落とし予定月（${formatMonth(before!.yearMonth)}）のカード集計は既に照合済みです。\nこの状態で更新すると集計にズレが生じます。\n続行しますか？`
  } else {
    message = `更新後の引き落とし予定月（${formatMonth(after!.yearMonth)}）のカード集計は既に照合済みです。\nこの状態で更新すると集計にズレが生じます。\n続行しますか？`
  }

  return confirm(message, { dangerous: true, confirmLabel: '続行', reverseButtons: true })
}

// --- 内容オートコンプリート ---
const descCompletions = ref<string[]>([])
const descInputFocused = ref(false)
const descActiveIndex = ref(-1)
let _descAbort: AbortController | null = null
let _descTimer: ReturnType<typeof setTimeout> | null = null
const DESC_DEBOUNCE_MS = 300

const showDescDropdown = computed(() =>
  descInputFocused.value && descCompletions.value.length > 0,
)

async function fetchDescCompletions(q: string): Promise<void> {
  _descAbort?.abort()
  _descAbort = new AbortController()
  const accountId = accountStore.currentAccountId
  if (!accountId || !q || q.length < 1) {
    descCompletions.value = []
    return
  }
  try {
    descCompletions.value = await descriptionCompletions(accountId as string, q, _descAbort.signal)
    descActiveIndex.value = -1
  } catch {
    // abort は無視
  }
}

function debouncedDescCompletions(q: string): void {
  if (_descTimer !== null) clearTimeout(_descTimer)
  _descTimer = setTimeout(() => {
    _descTimer = null
    fetchDescCompletions(q)
  }, DESC_DEBOUNCE_MS)
}

let _descJustSelected = false

function selectDescCompletion(value: string): void {
  _descJustSelected = true
  form.description = value
  descCompletions.value = []
  descActiveIndex.value = -1
}

function onDescBlur(): void {
  descInputFocused.value = false
}

function onDescKeydown(e: KeyboardEvent): void {
  if (!showDescDropdown.value) return
  const len = descCompletions.value.length
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    descActiveIndex.value = (descActiveIndex.value + 1) % len
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    descActiveIndex.value = (descActiveIndex.value - 1 + len) % len
  } else if (e.key === 'Enter' && descActiveIndex.value >= 0) {
    e.preventDefault()
    const selected = descCompletions.value[descActiveIndex.value]
    if (selected) selectDescCompletion(selected)
  } else if (e.key === 'Escape') {
    descCompletions.value = []
  }
}

// --- 内容欄に書かれた金額の検知 ---
const amountInputRef = ref<HTMLInputElement | null>(null)

/**
 * 内容欄に金額らしき数値があれば検出結果を返す。
 * 金額欄に既に値がある場合は、内容の数値は意図的な記述（例: 型番や補足）とみなして警告しない。
 */
const amountInDescription = computed(() => {
  // v-model.number は未入力時に空文字になるため、0 と空文字を「未入力」とみなす
  if (form.baseAmount) return null
  return detectAmountInDescription(form.description)
})

/** 検出した金額を金額欄に移し、内容欄からは取り除いて金額欄にフォーカスする */
function moveAmountFromDescription(): void {
  const detected = amountInDescription.value
  if (!detected) return
  // 内容の書き換えでオートコンプリート候補を再取得しない
  _descJustSelected = true
  descCompletions.value = []
  form.description = detected.descriptionWithoutAmount
  form.baseAmount = detected.amount
  nextTick(() => amountInputRef.value?.focus())
}

// 内容変更時にカテゴリ推測を実行 + オートコンプリート
watch(() => form.description, (newVal) => {
  debouncedSuggest(newVal)
  if (_descJustSelected) {
    _descJustSelected = false
    return
  }
  debouncedDescCompletions(newVal)
})

// API算出結果が変わったら引き落とし予定月を自動更新
// 編集時は支払い方法が変更された場合のみ自動反映する
watch(calculatedSettlementMonth, (newVal) => {
  if (!isEdit.value || paymentMethodChanged.value) {
    form.override_year_month = newVal
    paymentMethodChanged.value = false
  }
})

// 収入に切り替えたら支払い方法・カテゴリをクリア
watch(() => form.type, (newType) => {
  if (newType === 'income') {
    form.payment_method_id = null
    form.category_id = null
    form.override_year_month = null
  }
  nextTick(() => checkScrollable())
})

/** 取引タイプを切り替える。収入に変更した場合はマイナス金額・レシート関連をリセットする */
function setType(type: 'income' | 'expense'): void {
  form.type = type
  if (type === 'income') {
    if (form.baseAmount < 0) form.baseAmount = 0
    form.pointUsage = null
    clearPendingReceipt()
    showReceiptPanel.value = false
  }
}

// --- レシート写真 ---
const receiptData = ref<ReceiptImageResponse | null>(null)
const receiptUploading = ref(false)
const receiptReparsing = ref(false)
const receiptError = ref('')
const receiptImageUrl = ref('')
const receiptImageFullUrl = ref('')
const receiptPdfUrl = ref('') // PDF レシートの blob URL（新タブ閲覧用）
const receiptImageExpanded = ref(false)
let receiptPollTimer: ReturnType<typeof setInterval> | null = null

// 新規追加時のレシート一時保持
const pendingReceiptFile = ref<File | null>(null)
const pendingReceiptPreviewUrl = ref('')
const pendingReceiptIsPdf = ref(false)

// ドキュメントクロッパー
const showDocumentCropper = ref(false)
const cropperSourceFile = ref<File | null>(null)
let cropperResolve: ((cropped: File | null) => void) | null = null
let cropperReject: ((error: unknown) => void) | null = null

/** 戻る操作でドキュメントクロッパーが中断されたことを表すマーカー */
class CropAbortError extends Error {}

function isPdfFile(file: File): boolean {
  return file.type === 'application/pdf' || /\.pdf$/i.test(file.name)
}

function isPdfMime(mime: string | undefined | null): boolean {
  return mime === 'application/pdf'
}

// クイックスキャン（取引登録前）
const receiptScanning = ref(false)
const receiptScanResult = ref<ReceiptQuickScanResponse | null>(null)
const receiptScanError = ref('')
const receiptQuickScanDone = ref(false)
let receiptQuickScanDoneTimer: ReturnType<typeof setTimeout> | null = null

/** レシート撮影パネルからの選択（パネルを閉じてファイルをセット後、画像のみ自動スキャンを実行） */
async function handleReceiptSelectFromPanel(event: Event): Promise<void> {
  showReceiptPanel.value = false
  const selected = await handleReceiptSelect(event)
  if (selected && pendingReceiptFile.value && !pendingReceiptIsPdf.value) {
    await handleQuickScan()
  }
}

/** レシートファイルを選択してリサイズ後にプレビューにセットする（スキャンはしない）。新しいファイルをセットした場合は true を返す */
async function handleReceiptSelect(event: Event): Promise<boolean> {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  const isFromCamera = target.hasAttribute('capture')
  target.value = ''
  if (!file) return false
  return applyReceiptFile(file, isFromCamera)
}

/** 呼び出し元から渡されたレシートを添付し、画像ならそのまま読み取る */
async function attachInitialReceipt(file: File): Promise<void> {
  const selected = await applyReceiptFile(file, false)
  if (selected && !pendingReceiptIsPdf.value) {
    await handleQuickScan()
  }
}

/** レシートファイルをリサイズしてプレビューにセットする。新しいファイルをセットした場合は true を返す */
async function applyReceiptFile(file: File, isFromCamera: boolean): Promise<boolean> {
  if (isPdfFile(file)) {
    if (pendingReceiptPreviewUrl.value) {
      URL.revokeObjectURL(pendingReceiptPreviewUrl.value)
      pendingReceiptPreviewUrl.value = ''
    }
    pendingReceiptIsPdf.value = true
    pendingReceiptFile.value = file
  } else {
    // カメラ撮影のみドキュメントクロッパーを表示
    let finalFile = file
    if (isFromCamera) {
      try {
        const cropped = await openDocumentCropper(file)
        if (cropped) finalFile = cropped
      } catch (e) {
        // 戻る操作で中断された場合は、既存の添付内容を変更せず終了する
        if (e instanceof CropAbortError) return false
        throw e
      }
    }
    if (pendingReceiptPreviewUrl.value) {
      URL.revokeObjectURL(pendingReceiptPreviewUrl.value)
      pendingReceiptPreviewUrl.value = ''
    }
    pendingReceiptIsPdf.value = false
    const resized = await resizeImageFile(finalFile)
    pendingReceiptFile.value = resized
    pendingReceiptPreviewUrl.value = URL.createObjectURL(resized)
  }
  receiptScanResult.value = null
  receiptScanError.value = ''
  return true
}

/** ドキュメントクロッパーを開いて結果を待つ */
function openDocumentCropper(file: File): Promise<File | null> {
  return new Promise((resolve, reject) => {
    cropperSourceFile.value = file
    cropperResolve = resolve
    cropperReject = reject
    showDocumentCropper.value = true
  })
}

function handleCropDone(croppedFile: File) {
  showDocumentCropper.value = false
  cropperSourceFile.value = null
  cropperResolve?.(croppedFile)
  cropperResolve = null
  cropperReject = null
}

/** スキップ操作: クロップせず元画像のまま処理を続行する */
function handleCropCancel() {
  showDocumentCropper.value = false
  cropperSourceFile.value = null
  cropperResolve?.(null)
  cropperResolve = null
  cropperReject = null
}

/** 戻る操作: レシート添付そのものを中断する */
function handleCropAbort() {
  showDocumentCropper.value = false
  cropperSourceFile.value = null
  cropperReject?.(new CropAbortError())
  cropperResolve = null
  cropperReject = null
}

/** 添付済み画像に対してクイックスキャンを実行し、フォームに反映する */
async function handleQuickScan(): Promise<void> {
  const accountId = accountStore.currentAccountId
  if (!accountId || !pendingReceiptFile.value) return
  if (pendingReceiptIsPdf.value) return // PDF はスキャン対象外

  receiptScanning.value = true
  receiptQuickScanDone.value = false
  receiptScanResult.value = null
  receiptScanError.value = ''
  if (receiptQuickScanDoneTimer) clearTimeout(receiptQuickScanDoneTimer)
  try {
    const result = await quickScanReceipt(accountId, pendingReceiptFile.value)
    receiptScanResult.value = result
    if (result.total > 0) form.baseAmount = result.total
    if (result.store_name) form.description = result.store_name
    if (result.receipt_date) form.transaction_date = result.receipt_date
    if (result.store_name) debouncedSuggest(result.store_name)
    receiptQuickScanDone.value = true
    receiptQuickScanDoneTimer = setTimeout(() => { receiptQuickScanDone.value = false }, 3000)
  } catch (e) {
    receiptScanError.value = e instanceof Error ? e.message : 'レシートの読み取りに失敗しました'
  } finally {
    receiptScanning.value = false
  }
}

function clearPendingReceipt(): void {
  if (pendingReceiptPreviewUrl.value) {
    URL.revokeObjectURL(pendingReceiptPreviewUrl.value)
  }
  pendingReceiptFile.value = null
  pendingReceiptPreviewUrl.value = ''
  pendingReceiptIsPdf.value = false
  receiptScanResult.value = null
  receiptScanError.value = ''
}

function stopReceiptPolling(): void {
  if (receiptPollTimer) {
    clearInterval(receiptPollTimer)
    receiptPollTimer = null
  }
}

/** OCR ステータスが pending/processing の場合にポーリングを開始する */
function startReceiptPollingIfNeeded(): void {
  stopReceiptPolling()
  if (
    !receiptData.value ||
    (receiptData.value.ocr_status !== 'pending' && receiptData.value.ocr_status !== 'processing')
  ) {
    return
  }
  const txId = transaction.value?.id
  const accountId = accountStore.currentAccountId
  if (!txId || !accountId) return

  receiptPollTimer = setInterval(async () => {
    try {
      const updated = await getReceipt(accountId, txId)
      receiptData.value = updated
      if (updated.ocr_status === 'done' || updated.ocr_status === 'error') {
        stopReceiptPolling()
      }
    } catch {
      stopReceiptPolling()
    }
  }, 2000)
}

// 複製ボタンで編集→複製に切り替わったとき、切り替わったことが伝わるよう先頭へ戻して強調する
const duplicateFlash = ref(false)
function startDuplicate(): void {
  // 入力中の内容はそのまま引き継ぎ、編集対象だけを外して新規追加に切り替える
  isDuplicate.value = true
  stopReceiptPolling()
  modalContentRef.value?.scrollTo({ top: 0, behavior: 'smooth' })
  duplicateFlash.value = true
}

// 編集モード時、レシート情報を読み込む
watch(isEdit, async (edit) => {
  if (edit && transaction.value?.has_receipt && accountStore.currentAccountId) {
    try {
      receiptData.value = await getReceipt(
        accountStore.currentAccountId,
        transaction.value.id,
      )
      const token = localStorage.getItem('access_token')
      const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {}
      // サムネイル取得（画像・ PDF 共通）
      const thumbUrl = getReceiptImageUrl(accountStore.currentAccountId, transaction.value.id, true)
      const thumbResp = await fetch(thumbUrl, { headers, cache: 'no-store' })
      if (thumbResp.ok) {
        receiptImageUrl.value = URL.createObjectURL(await thumbResp.blob())
      }
      if (isPdfMime(receiptData.value.mime_type)) {
        // PDF: オリジナル PDF を blob URL で保持（新タブ表示用）
        const pdfUrl = getReceiptImageUrl(accountStore.currentAccountId, transaction.value.id)
        const pdfResp = await fetch(pdfUrl, { headers, cache: 'no-store' })
        if (pdfResp.ok) {
          receiptPdfUrl.value = URL.createObjectURL(await pdfResp.blob())
        }
      } else {
        // 画像: フルサイズ取得（拡大表示用）
        const fullUrl = getReceiptImageUrl(accountStore.currentAccountId, transaction.value.id)
        const fullResp = await fetch(fullUrl, { headers, cache: 'no-store' })
        if (fullResp.ok) {
          receiptImageFullUrl.value = URL.createObjectURL(await fullResp.blob())
        }
      }
      startReceiptPollingIfNeeded()
    } catch {
      // レシート未登録の場合は無視
    }
  }
}, { immediate: true })

async function handleReceiptUpload(event: Event): Promise<void> {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  if (!file || !transaction.value || !accountStore.currentAccountId) return
  const isFromCamera = target.hasAttribute('capture')
  target.value = '' // 同じファイルを再選択可にする

  receiptUploading.value = true
  receiptError.value = ''
  try {
    let upload: File
    if (isPdfFile(file)) {
      upload = file
    } else if (isFromCamera) {
      const cropped = await openDocumentCropper(file)
      upload = await resizeImageFile(cropped || file)
    } else {
      upload = await resizeImageFile(file)
    }
    const result = await uploadReceipt(
      accountStore.currentAccountId,
      transaction.value.id,
      upload,
    )
    receiptData.value = result
    // 既存の URL を破棄
    if (receiptImageUrl.value) { URL.revokeObjectURL(receiptImageUrl.value); receiptImageUrl.value = '' }
    if (receiptImageFullUrl.value) { URL.revokeObjectURL(receiptImageFullUrl.value); receiptImageFullUrl.value = '' }
    if (receiptPdfUrl.value) { URL.revokeObjectURL(receiptPdfUrl.value); receiptPdfUrl.value = '' }
    const token = localStorage.getItem('access_token')
    const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {}
    const thumbUrl = getReceiptImageUrl(accountStore.currentAccountId, transaction.value.id, true)
    const thumbResp = await fetch(thumbUrl, { headers, cache: 'no-store' })
    if (thumbResp.ok) {
      receiptImageUrl.value = URL.createObjectURL(await thumbResp.blob())
    }
    if (isPdfMime(result.mime_type)) {
      const pdfUrl = getReceiptImageUrl(accountStore.currentAccountId, transaction.value.id)
      const pdfResp = await fetch(pdfUrl, { headers, cache: 'no-store' })
      if (pdfResp.ok) {
        receiptPdfUrl.value = URL.createObjectURL(await pdfResp.blob())
      }
    } else {
      const fullUrl = getReceiptImageUrl(accountStore.currentAccountId, transaction.value.id)
      const fullResp = await fetch(fullUrl, { headers, cache: 'no-store' })
      if (fullResp.ok) {
        receiptImageFullUrl.value = URL.createObjectURL(await fullResp.blob())
      }
    }
    // OCR がバックグラウンドなのでポーリング開始
    startReceiptPollingIfNeeded()
  } catch (e) {
    // 戻る操作で中断された場合はエラー表示しない
    if (!(e instanceof CropAbortError)) {
      receiptError.value = e instanceof Error ? e.message : 'レシートのアップロードに失敗しました'
    }
  } finally {
    receiptUploading.value = false
  }
}

async function handleReparseReceipt(): Promise<void> {
  if (!transaction.value || !accountStore.currentAccountId) return
  if (receiptReparsing.value) return
  if (receiptData.value?.ocr_status === 'pending' || receiptData.value?.ocr_status === 'processing') return
  receiptError.value = ''
  receiptReparsing.value = true
  try {
    const result = await reparseReceipt(
      accountStore.currentAccountId,
      transaction.value.id,
    )
    receiptData.value = result
    startReceiptPollingIfNeeded()
  } catch (e: unknown) {
    const err = e as { response?: { data?: { detail?: string } } }
    receiptError.value = err.response?.data?.detail ?? '再読み取りに失敗しました'
  } finally {
    receiptReparsing.value = false
  }
}

async function handleDeleteReceipt(): Promise<void> {
  if (!transaction.value || !accountStore.currentAccountId) return
  if (!await confirm('レシート画像を削除しますか？', { dangerous: true })) return
  stopReceiptPolling()
  try {
    await deleteReceipt(accountStore.currentAccountId, transaction.value.id)
    receiptData.value = null
    if (receiptImageUrl.value) URL.revokeObjectURL(receiptImageUrl.value)
    if (receiptImageFullUrl.value) URL.revokeObjectURL(receiptImageFullUrl.value)
    if (receiptPdfUrl.value) URL.revokeObjectURL(receiptPdfUrl.value)
    receiptImageUrl.value = ''
    receiptImageFullUrl.value = ''
    receiptPdfUrl.value = ''
  } catch (e) {
    receiptError.value = e instanceof Error ? e.message : 'レシートの削除に失敗しました'
  }
}

onBeforeUnmount(() => {
  releaseBackGuard?.()

  stopReceiptPolling()
  if (receiptQuickScanDoneTimer) clearTimeout(receiptQuickScanDoneTimer)
  if (pendingReceiptPreviewUrl.value) URL.revokeObjectURL(pendingReceiptPreviewUrl.value)
  if (receiptImageUrl.value) URL.revokeObjectURL(receiptImageUrl.value)
  if (receiptImageFullUrl.value) URL.revokeObjectURL(receiptImageFullUrl.value)
  if (receiptPdfUrl.value) URL.revokeObjectURL(receiptPdfUrl.value)
})

/** 削除・取引キャンセルの選択パネルを開く（開く前にカード集計の照合済みチェックを行う） */
async function openActionPanel(): Promise<void> {
  if (!await confirmReconciledIfNeeded('delete')) return
  showActionPanel.value = true
}

async function handleDelete(): Promise<void> {
  if (!transaction.value) return
  showActionPanel.value = false
  const { id, description } = transaction.value
  const label = description || '取引'
  if (!await confirm(`「${label}」を削除しますか？`, { dangerous: true })) return
  isSubmitting.value = true
  try {
    await transactionStore.removeTransaction(id)
    // 誤って削除した場合に備え、削除後すぐ「元に戻す」を提示する
    toast(`「${label}」を削除しました`, 'info', 8000, {
      label: '元に戻す',
      handler: async () => {
        try {
          await transactionStore.restoreTransactionById(id)
          toast(`「${label}」を元に戻しました`, 'success')
        } catch {
          toast('元に戻せませんでした。設定画面の削除済み取引から復元してください', 'error')
        }
      },
    })
    emit('deleted')
    emit('close')
  } catch {
    errorMessage.value = '削除に失敗しました'
  } finally {
    isSubmitting.value = false
  }
}

async function handleCancel(): Promise<void> {
  if (!transaction.value || !accountStore.currentAccountId) return
  showActionPanel.value = false
  isSubmitting.value = true
  try {
    await cancelTransaction(accountStore.currentAccountId, transaction.value.id)
    emit('cancel-changed')
    emit('close')
  } catch {
    errorMessage.value = '取引キャンセルに失敗しました'
  } finally {
    isSubmitting.value = false
  }
}

async function handleUncancel(): Promise<void> {
  if (!transaction.value || !accountStore.currentAccountId) return
  showActionPanel.value = false
  isSubmitting.value = true
  try {
    await uncancelTransaction(accountStore.currentAccountId, transaction.value.id)
    emit('cancel-changed')
    emit('close')
  } catch {
    errorMessage.value = 'キャンセル解除に失敗しました'
  } finally {
    isSubmitting.value = false
  }
}

async function handleRestore(): Promise<void> {
  if (!transaction.value || !accountStore.currentAccountId) return
  isSubmitting.value = true
  try {
    await restoreTransaction(accountStore.currentAccountId, transaction.value.id)
    emit('restored')
    emit('close')
  } catch {
    errorMessage.value = '復元に失敗しました'
  } finally {
    isSubmitting.value = false
  }
}

async function handleSubmit(): Promise<void> {
  if (dateWarning.value && !await confirm(dateWarning.value)) return
  if (form.baseAmount <= 0 && !(form.type === 'expense' && form.baseAmount < 0)) {
    errorMessage.value = '金額は1円以上を入力してください'
    return
  }
  if (normalizedPointUsage.value !== null && normalizedPointUsage.value > form.baseAmount) {
    errorMessage.value = 'ポイント利用額が金額を超えています'
    return
  }
  if (!await confirmReconciledIfNeeded(isEdit.value ? 'update' : 'create')) return
  isSubmitting.value = true
  errorMessage.value = ''

  try {
    const pointUsage = form.type === 'expense' ? normalizedPointUsage.value : null
    const data = {
      type: form.type,
      amount: form.baseAmount - (pointUsage ?? 0),
      point_usage: pointUsage,
      category_id: form.category_id || null,
      description: form.description,
      transaction_date: form.transaction_date,
      payment_method_id: form.payment_method_id || null,
      status: form.status,
      override_year_month: isSelectedCreditCard.value ? (form.override_year_month || null) : null,
      // 照合済みの引き落とし月への影響は confirmReconciledIfNeeded で利用者に確認済み
      allow_reconciled: true,
    }

    let saved: TransactionResponse
    if (isEdit.value && transaction.value) {
      saved = await transactionStore.editTransaction(transaction.value.id, data)
    } else {
      saved = await transactionStore.addTransaction(data)
    }

    // 新規作成時にレシートが撮影済みならアップロード
    if (!isEdit.value && pendingReceiptFile.value && accountStore.currentAccountId) {
      try {
        await uploadReceipt(
          accountStore.currentAccountId,
          saved.id,
          pendingReceiptFile.value,
        )
      } catch {
        // レシートアップロード失敗は取引保存を妨げない
      }
      clearPendingReceipt()
    }

    emit('saved', saved)
    emit('close')
  } catch {
    errorMessage.value = '保存に失敗しました。入力内容を確認してください。'
  } finally {
    isSubmitting.value = false
  }
}
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: flex-end;
  justify-content: center;
  z-index: 200;
  animation: overlayFadeIn 0.2s ease;
}

@keyframes overlayFadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

.modal-content-wrapper {
  position: relative;
  width: 100%;
  max-width: 640px;
  max-height: 90vh;
  max-height: 90dvh;
  display: flex;
  flex-direction: column;
  animation: modalSlideUp 0.25s ease;
}

@keyframes modalSlideUp {
  from { opacity: 0; transform: translateY(24px); }
  to { opacity: 1; transform: translateY(0); }
}

.scroll-hint {
  position: absolute;
  bottom: 12px;
  left: 50%;
  transform: translateX(-50%);
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  animation: scroll-bounce 1.5s ease-in-out infinite;
  z-index: 210;
  pointer-events: auto;
}

.scroll-hint-icon {
  width: 18px;
  height: 18px;
  color: #fff;
}

@keyframes scroll-bounce {
  0%, 100% { transform: translateX(-50%) translateY(0); }
  50% { transform: translateX(-50%) translateY(5px); }
}

.modal-content {
  background: #fff;
  border-radius: 16px 16px 0 0;
  width: 100%;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  box-sizing: border-box;
  scrollbar-width: none;
}

.modal-content::-webkit-scrollbar {
  display: none;
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  position: sticky;
  top: 0;
  background: #fff;
  z-index: 1;
  padding: 1.5rem 1rem 0.75rem;
}

.modal-header h2 {
  font-size: 1.1rem;
  font-weight: 700;
  margin: 0;
  color: #111827;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}

.btn-header-action {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  background: none;
  border: 1px solid #e5e7eb;
  font-size: 0.8rem;
  cursor: pointer;
  padding: 0.35rem 0.6rem;
  border-radius: 6px;
  opacity: 0.7;
  transition: opacity 0.2s, background 0.2s;
  line-height: 1;
  white-space: nowrap;
}

.btn-header-action:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.btn-header-duplicate:hover {
  opacity: 1;
  background: #eff6ff;
  border-color: #bfdbfe;
}

.btn-header-delete:hover {
  opacity: 1;
  background: #fef2f2;
  border-color: #fecaca;
}

/* ── 複製中バナー ── */
.duplicate-banner {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0 1rem 1rem;
  padding: 0.6rem 0.75rem;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 10px;
  animation: duplicateBannerIn 0.45s ease;
}

.duplicate-banner-icon {
  display: inline-flex;
  align-items: center;
  color: #2563eb;
  flex-shrink: 0;
}

.duplicate-banner-text {
  font-size: 0.85rem;
  font-weight: 600;
  color: #1e40af;
  flex: 1;
  min-width: 0;
}

/* 編集→複製の切り替え時にフォームを入れ替えたように見せる */
.form.is-flashing {
  animation: duplicateFormSwap 0.35s ease;
}

@keyframes duplicateBannerIn {
  0% { opacity: 0; transform: translateY(-8px) scale(0.98); }
  60% { opacity: 1; transform: translateY(0) scale(1.01); box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.18); }
  100% { transform: scale(1); box-shadow: 0 0 0 0 rgba(37, 99, 235, 0); }
}

@keyframes duplicateFormSwap {
  from { opacity: 0.3; transform: translateX(12px); }
  to { opacity: 1; transform: translateX(0); }
}

@media (prefers-reduced-motion: reduce) {
  .duplicate-banner,
  .form.is-flashing {
    animation: none;
  }
}

/* ── 削除済み・キャンセル済みバナー（角丸の四角いバルーン） ── */
.deleted-banner {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0 1rem 1rem;
  padding: 0.6rem 0.75rem;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 10px;
  flex-wrap: wrap;
}

.deleted-banner-icon {
  display: inline-flex;
  align-items: center;
  color: #dc2626;
  flex-shrink: 0;
}

.deleted-banner-text {
  font-size: 0.85rem;
  font-weight: 600;
  color: #991b1b;
  flex: 1;
  min-width: 0;
}

.deleted-banner-btn {
  background: #2563eb;
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.3rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.2s;
}

.deleted-banner-btn:hover {
  background: #1d4ed8;
}

.deleted-banner-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.cancelled-banner {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0 1rem 1rem;
  padding: 0.6rem 0.75rem;
  background: #fff7ed;
  border: 1px solid #fed7aa;
  border-radius: 10px;
  flex-wrap: wrap;
}

.cancelled-banner-icon {
  display: inline-flex;
  align-items: center;
  color: #ea580c;
  flex-shrink: 0;
}

.cancelled-banner-text {
  font-size: 0.85rem;
  font-weight: 600;
  color: #9a3412;
  flex: 1;
  min-width: 0;
}

.cancelled-banner-btn {
  background: #ea580c;
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.3rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.2s;
}

.cancelled-banner-btn:hover {
  background: #c2410c;
}

.cancelled-banner-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

/* ── アクション選択パネル ── */
.action-panel-overlay {
  position: absolute;
  inset: 0;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: flex-end;
  border-radius: 16px 16px 0 0;
  z-index: 10;
}

.action-panel {
  width: 100%;
  background: #fff;
  border-radius: 16px 16px 0 0;
  padding: 1.25rem 1rem 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.action-panel-title {
  font-size: 0.85rem;
  font-weight: 600;
  color: #6b7280;
  margin: 0 0 0.25rem;
  text-align: center;
}

.action-option {
  display: flex;
  align-items: flex-start;
  gap: 0.85rem;
  width: 100%;
  border: 1.5px solid #e5e7eb;
  border-radius: 10px;
  padding: 0.85rem 1rem;
  background: #f9fafb;
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s, background 0.15s;
}

.action-option:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.option-cancel {
  border-color: #fde68a;
  background: #fffbeb;
}

.option-cancel:not(:disabled):hover {
  border-color: #b45309;
  background: #fef3c7;
}

.option-uncancel {
  border-color: #a7f3d0;
  background: #f0fdf4;
}

.option-uncancel:not(:disabled):hover {
  border-color: #059669;
  background: #d1fae5;
}

.option-delete {
  border-color: #fecaca;
  background: #fff5f5;
}

.option-delete:not(:disabled):hover {
  border-color: #dc2626;
  background: #fee2e2;
}

.option-icon {
  display: inline-flex;
  align-items: center;
  line-height: 1;
  flex-shrink: 0;
  margin-top: 0.1rem;
}

.option-body {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
}

.option-title {
  font-size: 0.95rem;
  font-weight: 700;
  color: #111827;
}

.option-desc {
  font-size: 0.78rem;
  color: #6b7280;
  line-height: 1.4;
}

.action-panel-back {
  align-self: center;
  background: none;
  border: none;
  font-size: 0.875rem;
  color: #6b7280;
  cursor: pointer;
  padding: 0.4rem 1.5rem;
  border-radius: 6px;
  transition: background 0.15s;
}

.action-panel-back:hover {
  background: #f3f4f6;
}

/* パネルのスライドアニメーション */
.action-panel-enter-active,
.action-panel-leave-active {
  transition: opacity 0.2s ease;
}

.action-panel-enter-active .action-panel,
.action-panel-leave-active .action-panel {
  transition: transform 0.25s ease;
}

.action-panel-enter-from,
.action-panel-leave-to {
  opacity: 0;
}

.action-panel-enter-from .action-panel,
.action-panel-leave-to .action-panel {
  transform: translateY(100%);
}

.btn-close:hover {
  opacity: 1;
  background: #f3f4f6;
  border-color: #d1d5db;
}

.form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  padding: 0 1rem;
}

.type-toggle {
  display: flex;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #e5e7eb;
}

.type-btn {
  flex: 1;
  padding: 0.65rem;
  font-size: 0.95rem;
  font-weight: 600;
  border: none;
  background: #f9fafb;
  color: #6b7280;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}

.type-btn.active {
  background: var(--theme-color);
  color: #fff;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}

.form-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
}

.required {
  color: #dc2626;
}

.form-input {
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0.65rem 0.75rem;
  font-size: 1rem;
  width: 100%;
  box-sizing: border-box;
  outline: none;
  transition: border-color 0.2s;
}

.form-input:focus {
  border-color: var(--theme-color);
}

.amount-row {
  display: flex;
  gap: 0.5rem;
  align-items: stretch;
}

.amount-input-wrap {
  flex: 1;
  position: relative;
}

.currency-symbol {
  position: absolute;
  left: 0.75rem;
  top: 50%;
  transform: translateY(-50%);
  font-size: 1rem;
  color: #374151;
  pointer-events: none;
}

.amount-input {
  padding-left: 1.75rem;
  font-size: 1.25rem;
  font-weight: 700;
}

.point-usage-row {
  display: flex;
  gap: 0.5rem;
  align-items: stretch;
  margin-top: 0.5rem;
}

.point-usage-input-wrap {
  flex: 1;
}

.point-usage-input {
  font-size: 1rem;
  font-weight: 500;
}


.point-usage-net {
  margin-top: 0.35rem;
  font-size: 0.875rem;
  color: #6b7280;
  font-weight: 600;
}

.calc-toggle-btn {
  background: #f3f4f6;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0 0.9rem;
  font-size: 0.875rem;
  font-weight: 600;
  color: #374151;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.15s;
}

.calc-toggle-btn:hover:not(:disabled) {
  background: #e5e7eb;
}

.calc-toggle-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

/* 電卓モーダル */
.calc-modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 210;
}

.calc-modal {
  background: #1c1c1e;
  border-radius: 16px;
  padding: 1rem;
  width: min(320px, calc(100vw - 2rem));
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}

.calc-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 0.1rem;
}

.calc-title {
  font-size: 0.875rem;
  font-weight: 600;
  color: #8e8e93;
}

.calc-close {
  display: inline-flex;
  align-items: center;
  background: none;
  border: none;
  color: #8e8e93;
  cursor: pointer;
  padding: 0.1rem 0.3rem;
  line-height: 1;
}

.calc-expr {
  font-size: 0.8rem;
  color: #8e8e93;
  text-align: right;
  min-height: 1.1rem;
  padding: 0 0.25rem;
}

.calc-display {
  text-align: right;
  font-size: 2.25rem;
  font-weight: 300;
  color: #fff;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 0 0.25rem;
  margin-bottom: 0.25rem;
}

.calc-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 0.4rem;
}

.calc-btn {
  background: #3a3a3c;
  border: none;
  border-radius: 8px;
  height: 3.25rem;
  font-size: 1rem;
  color: #fff;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  transition: filter 0.1s;
}

.calc-btn:active {
  filter: brightness(0.75);
}

.calc-btn.func {
  background: #636366;
}

.calc-btn.op {
  background: #ff9f0a;
}

.calc-btn.tax {
  background: #2c2c2e;
  font-size: 0.8rem;
  color: #c7c7cc;
  border: 1px solid #48484a;
}

.calc-apply-btn {
  background: #30d158;
  color: #fff;
  border: none;
  border-radius: 8px;
  padding: 0.875rem;
  font-size: 0.95rem;
  font-weight: 600;
  cursor: pointer;
  width: 100%;
  margin-top: 0.25rem;
  transition: filter 0.1s;
}

.calc-apply-btn:hover {
  filter: brightness(1.05);
}

.date-warning {
  color: #d97706;
  font-size: 0.8rem;
  margin-top: 0.25rem;
}

.form-hint {
  font-size: 0.7rem;
  color: #9ca3af;
  margin: 0;
}

.form-hint-warn {
  color: #d97706;
}

.settlement-date-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: stretch;
}

.settlement-date-row .form-input {
  flex: 1 1 140px;
  min-width: 140px;
}

.month-shift-btn {
  background: #f3f4f6;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0 0.75rem;
  font-size: 0.875rem;
  font-weight: 600;
  color: #374151;
  cursor: pointer;
  flex-shrink: 0;
  white-space: nowrap;
  transition: background 0.15s;
}

.month-shift-btn:hover:not(:disabled) {
  background: #e5e7eb;
}

.month-shift-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.auto-calc-btn {
  background: #f3f4f6;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0 0.9rem;
  font-size: 0.875rem;
  font-weight: 600;
  color: #374151;
  cursor: pointer;
  flex-shrink: 0;
  white-space: nowrap;
  transition: background 0.15s;
}

.auto-calc-btn:hover {
  background: #e5e7eb;
}

.status-toggle {
  display: flex;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #e5e7eb;
}

.status-btn {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  padding: 0.65rem;
  font-size: 0.875rem;
  font-weight: 600;
  border: none;
  background: #f9fafb;
  color: #6b7280;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}

.status-btn.active {
  background: #059669;
  color: #fff;
}

.status-btn-pending.active {
  background: #f59e0b;
  color: #fff;
}


.error-msg {
  font-size: 0.875rem;
  color: #dc2626;
  background: #fef2f2;
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  margin: 0;
}

.form-actions {
  display: flex;
  gap: 0.75rem;
  padding: 0.75rem 1rem max(1.25rem, env(safe-area-inset-bottom));
  margin-top: 0.5rem;
}

.btn {
  flex: 1;
  padding: 0.875rem;
  border-radius: 8px;
  font-size: 1rem;
  font-weight: 600;
  cursor: pointer;
  border: none;
  transition: opacity 0.2s;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-cancel {
  background: #f3f4f6;
  color: #374151;
}

.btn-submit {
  background: var(--theme-color);
  color: #fff;
}

@media (min-width: 768px) {
  .modal-overlay {
    align-items: center;
  }

  .modal-content-wrapper {
    max-height: 80vh;
    max-height: 80dvh;
  }

  .modal-content {
    border-radius: 16px;
  }

  .action-panel-overlay {
    position: fixed;
    align-items: center;
    justify-content: center;
    padding: 1rem;
    border-radius: 0;
  }

  .action-panel {
    max-width: 400px;
    border-radius: 16px;
  }

  .action-panel-enter-from .action-panel,
  .action-panel-leave-to .action-panel {
    transform: scale(0.95) translateY(-8px);
  }
}

/* --- 自動推測チップ --- */
.suggest-chip-row {
  margin-top: 4px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.suggest-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px;
  border-radius: 16px;
  border: 1px dashed #9ca3af;
  background: #fff;
  color: #374151;
  font-size: 0.85rem;
  cursor: pointer;
  transition: border-color 0.15s, color 0.15s, background 0.15s;
}

.suggest-chip:hover {
  border-style: solid;
  background: #f3f4f6;
}

.suggest-high,
.suggest-medium,
.suggest-low {
  border-color: #f59e0b;
  color: #92400e;
}

.suggest-high:hover,
.suggest-medium:hover,
.suggest-low:hover {
  background: #fffbeb;
  border-style: solid;
}

.suggest-loading {
  margin-top: 4px;
  font-size: 0.8rem;
  color: #9e9e9e;
  display: flex;
  align-items: center;
  gap: 6px;
}

.spinner-small {
  display: inline-block;
  width: 12px;
  height: 12px;
  border: 2px solid #ccc;
  border-top-color: #666;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

/* --- 内容オートコンプリート --- */
.desc-autocomplete-group {
  position: relative;
}

.desc-amount-warning {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.5rem;
  margin-top: 0.3rem;
  font-size: 0.8rem;
  color: #d97706;
}

.desc-amount-warning-text {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  min-width: 0;
  overflow-wrap: anywhere;
}

.desc-amount-warning-btn {
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 6px;
  color: #b45309;
  font-size: 0.8rem;
  font-weight: 600;
  padding: 0.2rem 0.6rem;
  cursor: pointer;
  white-space: nowrap;
}

.desc-amount-warning-btn:hover {
  background: #fef3c7;
}

.desc-dropdown {
  position: absolute;
  left: 0;
  right: 0;
  top: 100%;
  z-index: 50;
  background: #fff;
  border: 1px solid #ddd;
  border-radius: 0 0 8px 8px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
  max-height: 200px;
  overflow-y: auto;
  margin: 0;
  padding: 0;
  list-style: none;
}

.desc-dropdown-item {
  padding: 10px 12px;
  font-size: 0.9rem;
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.desc-dropdown-item:hover,
.desc-dropdown-item--active {
  background: #f0f4ff;
}

/* --- 日付行 --- */
.date-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.date-row .form-input {
  flex: 1;
}

.btn-receipt-quick {
  flex-shrink: 0;
  padding: 0.65rem 12px;
  align-self: stretch;
  font-size: 0.82rem;
  font-weight: 600;
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s;
  line-height: 1;
}

.btn-receipt-quick:hover {
  background: #e0f2fe;
}

.btn-receipt-quick:disabled {
  opacity: 0.6;
  cursor: not-allowed;
  background: none;
}

.receipt-quick-status {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  font-size: 0.82rem;
  color: #6b7280;
}

.receipt-quick-status--ok {
  color: #16a34a;
}

.receipt-quick-status--error {
  color: #dc2626;
}

/* --- レシート --- */
.receipt-upload-area {
  margin-top: 6px;
  display: flex;
  gap: 8px;
}

.receipt-upload-btn {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px 16px;
  font-size: 0.78rem;
  font-weight: 600;
  color: #374151;
  background: #f9fafb;
  border: 1.5px solid #e5e7eb;
  border-radius: 10px;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s, color 0.15s;
}

.receipt-upload-btn:hover {
  background: color-mix(in srgb, var(--theme-color) 8%, #fff);
  border-color: var(--theme-color);
  color: var(--theme-color);
}

.receipt-file-input {
  display: none;
}

.receipt-loading {
  padding: 12px 0;
  font-size: 0.85rem;
  color: #6b7280;
}

.receipt-ocr-status {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 0;
  font-size: 0.85rem;
  color: #6b7280;
}

.receipt-ocr-error {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 0;
  font-size: 0.85rem;
  color: #dc2626;
}

.receipt-scan-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0.5rem 0;
  font-size: 0.85rem;
  color: #6b7280;
}

.receipt-scan-trigger-area {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.btn-receipt-scan {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0.7rem 1.1rem;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--theme-color);
  background: #fff;
  border: 1.5px solid var(--theme-color);
  border-radius: 10px;
  cursor: pointer;
  transition: background 0.15s;
  width: 100%;
  box-sizing: border-box;
}

.btn-receipt-scan:hover {
  background: color-mix(in srgb, var(--theme-color) 8%, transparent);
}

.receipt-scan-result {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 10px 12px;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 8px;
  font-size: 0.82rem;
}

.receipt-scan-ok {
  color: #16a34a;
  font-weight: 600;
}

.receipt-scan-field {
  color: #374151;
  background: #fff;
  border: 1px solid #d1fae5;
  border-radius: 4px;
  padding: 2px 7px;
}

.btn-receipt-scan-retry {
  background: none;
  border: none;
  font-size: 0.78rem;
  color: #6b7280;
  cursor: pointer;
  text-decoration: underline;
  padding: 0;
  margin-left: auto;
}

.receipt-scan-error {
  padding: 10px 12px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 8px;
  font-size: 0.82rem;
  color: #dc2626;
}

.receipt-preview {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  margin-top: 6px;
}

.receipt-top {
  display: flex;
  flex-direction: row;
  align-items: stretch;
  gap: 0.75rem;
  height: 80px;
}

.receipt-image-wrap {
  flex-shrink: 0;
  width: 80px;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
  background: #f3f4f6;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.receipt-actions-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 6px;
}

.receipt-actions-grid--3 {
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
}

.receipt-actions-grid--3 .btn-receipt-delete {
  grid-column: 1 / -1;
}

.receipt-thumb {
  width: 80px;
  height: 80px;
  display: block;
  object-fit: contain;
  cursor: pointer;
  transition: opacity 0.15s;
}

.receipt-thumb:hover {
  opacity: 0.8;
}

.receipt-thumb-link {
  display: block;
  line-height: 0;
}

.receipt-thumb-link .receipt-thumb {
  cursor: pointer;
}

.receipt-thumb--pdf {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  background: #f4f6f8;
  border: 1px solid #d0d7de;
  border-radius: 4px;
  text-decoration: none;
  color: #24292f;
  padding: 4px;
  box-sizing: border-box;
  text-align: center;
  overflow: hidden;
}

.receipt-thumb--pdf .pdf-icon {
  font-size: 1.6rem;
  line-height: 1;
}

.receipt-thumb--pdf .pdf-filename {
  font-size: 0.65rem;
  line-height: 1.1;
  word-break: break-all;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.receipt-image-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.8);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 300;
  cursor: pointer;
}

.receipt-image-full {
  max-width: 90vw;
  max-height: 90vh;
  object-fit: contain;
  border-radius: 8px;
}

.receipt-items-list {
  display: grid;
  grid-template-columns: 1fr auto auto;
  align-items: stretch;
  row-gap: 2px;
  margin-bottom: 8px;
  font-size: 0.82rem;
}

.receipt-item-name {
  display: flex;
  align-items: center;
  color: #374151;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 4px 4px 4px 8px;
  background: #f9fafb;
  border-radius: 4px 0 0 4px;
}

.receipt-item-amount {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  color: #111827;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  padding: 4px 0;
  background: #f9fafb;
}

.receipt-item-unit {
  display: flex;
  align-items: center;
  color: #9ca3af;
  font-size: 0.75rem;
  white-space: nowrap;
  padding: 4px 8px 4px 4px;
  background: #f9fafb;
  border-radius: 0 4px 4px 0;
}

.receipt-ocr-model {
  grid-column: 1 / -1;
  margin: 4px 2px 0;
  color: #9ca3af;
  font-size: 0.72rem;
  text-align: left;
  word-break: break-all;
}

.btn-receipt-action {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  font-size: 0.78rem;
  font-weight: 600;
  color: #374151;
  background: #f9fafb;
  border: 1.5px solid #e5e7eb;
  border-radius: 10px;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s, color 0.15s;
  width: 100%;
  box-sizing: border-box;
}

.btn-receipt-action:hover {
  background: color-mix(in srgb, var(--theme-color) 8%, #fff);
  border-color: var(--theme-color);
  color: var(--theme-color);
}

.btn-receipt-action:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.btn-receipt-action:disabled:hover {
  background: #f9fafb;
  border-color: #e5e7eb;
  color: #374151;
}

.btn-receipt-delete {
  color: #dc2626;
  border-color: #fecaca;
  background: #fff5f5;
}

.btn-receipt-delete:hover {
  background: #fee2e2;
  border-color: #dc2626;
  color: #dc2626;
}
</style>
