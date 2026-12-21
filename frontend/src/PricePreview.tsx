import { useState } from 'react'
import { Field, NumberField, Pair, Tip, usePlay } from './context'
import { credits } from './types'

// Text editing and integer-cents settlement stay separate. A malformed
// decimal has no effective value, even while the input still has focus.
export function AmountField({
  label,
  cents,
  set,
}: {
  label: string
  cents: number
  set: (v: number) => void
}) {
  const [entry, update] = useState(String(cents / 100))
  const edit = (s: string) => {
    update(s)
    const [whole, part = ''] = s.split('.')
    set(/^\d{1,7}(?:\.\d{0,2})?$/.test(s) ? Number(whole) * 100 + Number(part.padEnd(2, '0')) : 0)
  }
  return (
    <Field label={label}>
      <input
        type="text"
        inputMode="decimal"
        maxLength={10}
        value={entry}
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => edit(e.target.value)}
        aria-invalid={!(cents > 0)}
      />
      {!(cents > 0) && <small className="warn">请输入大于 0 的数，最多两位小数。</small>}
    </Field>
  )
}
function limits(cents: number, loss: number) {
  return {
    up: Math.ceil(cents / 100),
    down: Math.floor(cents / 100),
    buy: Math.max(Math.floor(cents / 100) + 1, Math.ceil((cents + loss) / 100)),
    sell: Math.max(0, Math.min(Math.ceil(cents / 100) - 1, Math.floor((cents - loss) / 100))),
  }
}
export default function PricePreview() {
  const { g } = usePlay()
  const [cents, price] = useState(150),
    [loss, cost] = useState(60),
    [count, qty] = useState(1)
  const batch = limits(cents * count, loss),
    single = limits(cents, loss)
  const ok = Number.isSafeInteger(count) && count >= 1 && count <= 1000000 && cents > 0 && loss > 0
  return (
    <details className="well">
      <summary>估值试算 · 生产与回收</summary>
      <Tip>
        用单价和每次损耗试算纯 credit 配方。取整之前先合计所有产物。这里只做计算，实际执行需要已注册配方。
      </Tip>
      <div className="cols">
        <AmountField label="理论单价" cents={cents} set={price} />
        <AmountField label="每次额外损耗" cents={loss} set={cost} />
        <NumberField label="试算件数" min={1} value={count} set={qty} />
      </div>
      {ok ? (
        <>
          <Pair label="理论合计">{credits(cents * count)} credit</Pair>
          <Pair label="仅按取整 · 生产至少 / 回收至多">
            {batch.up} / {batch.down}
          </Pair>
          <Pair label="整批含损耗 · 生产至少 / 回收至多">
            {batch.buy} / {batch.sell}
          </Pair>
          <Pair label="逐件含损耗 · 生产至少 / 回收至多">
            {single.buy * count} / {single.sell * count}
          </Pair>
          <Pair label="另付行动费 · 整批 / 逐件">
            {g.Config.Fee} / {g.Config.Fee * count} credit
          </Pair>
          <Tip>回收上限为 0 时无可兑付的 credit。实际制造还需本地物资、容量和严格折损校验。</Tip>
        </>
      ) : (
        <Tip>请检查单价、损耗和正整数件数。</Tip>
      )}
    </details>
  )
}
