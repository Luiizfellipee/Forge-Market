import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Trash2 } from 'lucide-react'
import { useEffect } from 'react'
import { Controller, useFieldArray, useForm } from 'react-hook-form'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { z } from 'zod'
import { ItemName, ItemSearch } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter } from '@/components/ui/overlays'
import { Field, Input, Textarea } from '@/components/ui/primitives'
import { api, errorMessage } from '@/lib/api'
import type { Profession, RecipeDetail } from '@/lib/types'

const schema = z.object({
  name: z.string().trim().min(1, 'Informe o nome'),
  profession: z.string().trim().min(1, 'Informe a profissão'),
  category: z.string().optional(),
  product: z.object({ id: z.number(), name: z.string(), icon_url: z.string().nullable(), quality: z.string().nullable() }).nullable(),
  yield_qty: z.coerce.number().positive('Deve ser maior que zero'),
  notes: z.string().optional(),
  ingredients: z
    .array(z.object({ item_id: z.number(), name: z.string(), icon_url: z.string().nullable(), quality: z.string().nullable(), quantity: z.coerce.number().positive('> 0') }))
    .min(1, 'Adicione pelo menos um ingrediente'),
})
type FormValues = z.input<typeof schema>
type FormOut = z.output<typeof schema>

export function RecipeFormDialog({ open, onOpenChange, recipe }: { open: boolean; onOpenChange: (o: boolean) => void; recipe?: RecipeDetail }) {
  const profs = useQuery({ queryKey: ['professions'], queryFn: () => api.get<{ professions: Profession[] }>('/professions'), enabled: open })
  const qc = useQueryClient()
  const navigate = useNavigate()
  const form = useForm<FormValues, unknown, FormOut>({
    resolver: zodResolver(schema),
    defaultValues: { name: '', profession: '', category: '', product: null, yield_qty: 1, notes: '', ingredients: [] },
  })
  const ings = useFieldArray({ control: form.control, name: 'ingredients' })
  useEffect(() => {
    if (open && recipe) {
      form.reset({
        name: recipe.name,
        profession: recipe.profession.name,
        category: recipe.category ?? '',
        product: recipe.product,
        yield_qty: recipe.yield_qty,
        notes: recipe.notes ?? '',
        ingredients: recipe.ingredients.map((i) => ({ item_id: i.item_id, name: i.name, icon_url: i.icon_url, quality: i.quality, quantity: i.quantity })),
      })
    } else if (open) form.reset({ name: '', profession: '', category: '', product: null, yield_qty: 1, notes: '', ingredients: [] })
  }, [open, recipe, form])

  const save = useMutation({
    mutationFn: (v: FormOut) => {
      const body = {
        name: v.name,
        profession: v.profession,
        category: v.category || null,
        product_item_id: v.product?.id ?? null,
        yield_qty: v.yield_qty,
        notes: v.notes || null,
        ingredients: v.ingredients.map((i) => ({ item_id: i.item_id, quantity: i.quantity })),
      }
      return recipe ? api.put<RecipeDetail>(`/recipes/${recipe.id}`, body) : api.post<RecipeDetail>('/recipes', body)
    },
    onSuccess: (r) => {
      toast.success(recipe ? 'Receita atualizada' : 'Receita criada')
      qc.invalidateQueries()
      onOpenChange(false)
      if (!recipe) navigate(`/crafting?recipe=${r.id}`)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const errors = form.formState.errors
  const product = form.watch('product')
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={recipe ? 'Editar receita manual' : 'Nova receita manual'} description="Receitas manuais complementam as importadas da fonte (ex.: conteúdo ainda não publicado na API)." wide>
        <form onSubmit={form.handleSubmit((v) => save.mutate(v))} className="grid gap-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Nome" error={errors.name?.message}>
              <Input {...form.register('name')} />
            </Field>
            <Field label="Profissão" error={errors.profession?.message}>
              <Input list="prof-list" {...form.register('profession')} />
              <datalist id="prof-list">
                {profs.data?.professions.map((p) => <option key={p.id} value={p.name} />)}
              </datalist>
            </Field>
            <Field label="Categoria">
              <Input {...form.register('category')} />
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Produto (opcional)" className="sm:col-span-2" hint="Deixe vazio para encantamentos/serviços sem item.">
              {product ? (
                <div className="flex items-center justify-between rounded-md border border-border bg-surface-2 px-3 py-1.5">
                  <ItemName name={product.name} quality={product.quality} icon={product.icon_url} size={22} />
                  <Button type="button" variant="ghost" size="xs" onClick={() => form.setValue('product', null)}>
                    Remover
                  </Button>
                </div>
              ) : (
                <ItemSearch onSelect={(it) => form.setValue('product', { id: it.id, name: it.name, icon_url: it.icon_url, quality: it.quality })} />
              )}
            </Field>
            <Field label="Quantidade produzida por craft" error={errors.yield_qty?.message} hint="Pode ser fracionária (rendimento médio).">
              <Input type="number" step="0.01" {...form.register('yield_qty')} />
            </Field>
          </div>
          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-medium text-text-2">Ingredientes</span>
              {errors.ingredients?.message && <span className="text-xs text-loss">{errors.ingredients.message}</span>}
            </div>
            <div className="space-y-2">
              {ings.fields.map((f, i) => (
                <div key={f.id} className="flex items-center gap-2">
                  <ItemName name={f.name} quality={f.quality} icon={f.icon_url} size={22} className="flex-1" />
                  <Controller control={form.control} name={`ingredients.${i}.quantity`} render={({ field }) => <Input type="number" step="0.01" className="w-28" {...field} value={field.value as number} aria-label="Quantidade" />} />
                  <Button type="button" variant="ghost" size="icon-sm" onClick={() => ings.remove(i)} aria-label="Remover ingrediente">
                    <Trash2 />
                  </Button>
                </div>
              ))}
              <ItemSearch
                placeholder="Adicionar ingrediente…"
                onSelect={(it) => {
                  if (ings.fields.some((f) => f.item_id === it.id)) return toast.info('Ingrediente já adicionado')
                  ings.append({ item_id: it.id, name: it.name, icon_url: it.icon_url, quality: it.quality, quantity: 1 })
                }}
              />
            </div>
          </div>
          <Field label="Observações">
            <Textarea {...form.register('notes')} />
          </Field>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={save.isPending}>
              Salvar receita
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
