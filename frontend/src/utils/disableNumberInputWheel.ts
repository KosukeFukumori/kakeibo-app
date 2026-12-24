/**
 * 数値入力欄（input[type="number"]）にフォーカスがある状態でホイールを回すと、ブラウザが値を増減させてしまう。
 * 金額などが意図せず変わるのを防ぐため、その場合は入力欄からフォーカスを外して値の変更を止める。
 * preventDefault ではなく blur にしているのは、ページのスクロールはそのまま効くようにするため。
 */
export function disableNumberInputWheel(): void {
  document.addEventListener(
    'wheel',
    (e) => {
      const target = e.target
      if (
        target instanceof HTMLInputElement &&
        target.type === 'number' &&
        document.activeElement === target
      ) {
        target.blur()
      }
    },
    { passive: true, capture: true },
  )
}
