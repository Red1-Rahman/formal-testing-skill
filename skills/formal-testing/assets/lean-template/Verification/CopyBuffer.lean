/-- Model of "copy n bytes from src into dst at offset off".
    Returns none when the copy would not fit (the real code must reject or error). -/
def copyInto (dst src : List UInt8) (off n : Nat) : Option (List UInt8) :=
  if n ≤ src.length ∧ off + n ≤ dst.length then
    some (dst.take off ++ src.take n ++ dst.drop (off + n))
  else none

/-- Safety: succeeds exactly when both source and destination bounds hold. -/
theorem copyInto_isSome_iff (dst src : List UInt8) (off n : Nat) :
    (copyInto dst src off n).isSome ↔ (n ≤ src.length ∧ off + n ≤ dst.length) := by
  unfold copyInto
  split <;> simp_all

/-- The buffer never grows or shrinks (no overflow, no truncation). -/
theorem copyInto_length (dst src r : List UInt8) (off n : Nat)
    (h : copyInto dst src off n = some r) : r.length = dst.length := by
  unfold copyInto at h
  split at h
  · rename_i hb
    obtain ⟨h1, h2⟩ := hb
    simp at h
    subst h
    simp [List.length_take, List.length_drop]
    omega
  · simp at h

/-- Bytes before the write window are untouched. -/
theorem copyInto_prefix (dst src r : List UInt8) (off n : Nat)
    (h : copyInto dst src off n = some r) : r.take off = dst.take off := by
  unfold copyInto at h
  split at h
  · rename_i hb
    obtain ⟨h1, h2⟩ := hb
    simp at h
    subst h
    rw [List.take_append_of_le_length (by simp; omega)]
    rw [List.take_take, Nat.min_self]
  · simp at h

/-- Bytes after the write window are untouched. -/
theorem copyInto_suffix (dst src r : List UInt8) (off n : Nat)
    (h : copyInto dst src off n = some r) : r.drop (off + n) = dst.drop (off + n) := by
  unfold copyInto at h
  split at h
  · rename_i hb
    obtain ⟨h1, h2⟩ := hb
    simp at h
    subst h
    have hl : (List.take off dst).length = off := by simp; omega
    have hn : (List.take n src).length = n := by simp; omega
    rw [← List.append_assoc, List.drop_append_of_le_length (by simp; omega)] <;> simp_all
  · simp at h

/-- The write window contains exactly the first n source bytes. -/
theorem copyInto_window (dst src r : List UInt8) (off n : Nat)
    (h : copyInto dst src off n = some r) : (r.drop off).take n = src.take n := by
  unfold copyInto at h
  split at h
  · rename_i hb
    obtain ⟨h1, h2⟩ := hb
    simp at h
    subst h
    have hl : (List.take off dst).length = off := by simp; omega
    have hn : (List.take n src).length = n := by simp; omega
    rw [List.drop_append_of_le_length (by omega)] <;> try skip
    all_goals simp_all
  · simp at h
