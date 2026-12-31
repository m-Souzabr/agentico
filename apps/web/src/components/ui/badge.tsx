import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

const badgeVariants = cva("inline-flex w-fit shrink-0 items-center rounded-sm px-[9px] py-[3px] text-[13px] font-semibold whitespace-nowrap", {
  variants: {
    variant: {
      ok: "bg-azul-claro text-foreground",
      revisar: "bg-destaque text-destaque-foreground inset-ring-2 inset-ring-escuro",
      vencido: "bg-laranja-claro text-foreground",
      antigo: "bg-border text-foreground",
    },
  },
  defaultVariants: { variant: "antigo" },
})

function Badge({
  className,
  variant = "antigo",
  asChild = false,
  ...props
}: React.ComponentProps<"span"> &
  VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "span"

  return (
    <Comp
      data-slot="badge"
      data-variant={variant}
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
