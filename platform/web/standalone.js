// Loaded only by the static build, before the UI module. One writer per origin.
;(() => {
  const storageName = 'ordiva.orbit-3'
  const tables = ['worlds', 'settings', 'receipts', 'marks', 'audit']
  const range = (id) => IDBKeyRange.bound([id], [id, []])
  const database = () =>
    new Promise((resolve, reject) => {
      const req = indexedDB.open(storageName, 1)
      req.onupgradeneeded = () => tables.forEach((name) => req.result.createObjectStore(name))
      req.onsuccess = () => resolve(req.result)
      req.onerror = req.onblocked = () => reject(new Error('无法打开 IndexedDB 存档，请检查浏览器权限。'))
    })

  function transact(db, op, arg) {
    return new Promise((resolve, reject) => {
      const tx = db.transaction(tables, op === 'save' ? 'readwrite' : 'readonly')
      const table = (name) => tx.objectStore(name)
      let value = null
      tx.oncomplete = () => resolve(JSON.stringify(value))
      tx.onabort = () => reject(tx.error)
      const read = (request, convert = (x) => x) => {
        request.onsuccess = () => {
          value = convert(request.result) ?? null
        }
      }
      try {
        switch (op) {
          case 'active':
            return read(table('settings').get('active'))
          case 'all':
            return read(table('worlds').getAll(), (rows) =>
              Object.fromEntries(rows.map((row) => [row.World.ID, row])),
            )
          case 'receipt':
            return read(table('receipts').get(arg))
          case 'at':
            return read(table('marks').get(arg))
          case 'marks':
            return read(table('marks').getAllKeys(range(arg)), (keys) =>
              keys.reverse().map(([, Tick, Seq]) => ({ Tick, Seq })),
            )
          case 'save': {
            const { ID, Tick, Seq } = arg.state.World
            table('worlds').put(arg.state, ID)
            if (arg.active) table('settings').put(ID, 'active')
            for (const r of arg.rows) table('receipts').put(r, [ID, r.Player, r.ID])
            for (const e of arg.events ?? []) table('audit').put(e, [ID, e.Seq])
            if (arg.checkpoint) {
              const marks = table('marks')
              marks.put(arg.state, [ID, Tick, Seq])
              const req = marks.getAllKeys(range(ID))
              req.onsuccess = () => req.result.slice(0, -24).forEach((key) => marks.delete(key))
            }
            return
          }
          default:
            throw new Error('Unknown storage request')
        }
      } catch (err) {
        tx.abort()
        reject(err)
      }
    })
  }

  window.ordivaWeb = new Promise((ready, fail) => {
    if (!navigator.locks || !window.indexedDB) {
      fail(new Error('请使用支持 IndexedDB 和 Web Locks 的浏览器，在 HTTPS 或 localhost 上打开。'))
      return
    }
    navigator.locks
      .request(storageName, { ifAvailable: true }, async (lock) => {
        if (!lock) throw new Error('已有标签页正在运行群岛。请先关闭该页，再刷新。')
        const db = await database()
        window.ordivaDB = (op, arg, done) => transact(db, op, JSON.parse(arg)).then(done, () => done(null))
        window.ordivaReady = (key, error) => (error ? fail(new Error(error)) : ready({ key }))
        const go = new Go()
        let instance
        try {
          const response = await fetch('./ordiva.wasm')
          if (!response.ok) throw new Error()
          const result = await WebAssembly.instantiate(await response.arrayBuffer(), go.importObject)
          instance = result.instance
        } catch {
          db.close()
          throw new Error('无法读取 ordiva.wasm')
        }
        await go.run(instance)
        db.close()
      })
      .catch(fail)
  }).catch((error) => ({ error: /^[\u3400-\u9fff]/.test(error?.message) ? error.message : '无法载入本地游戏' }))
})()
