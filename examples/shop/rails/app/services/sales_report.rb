class SalesReport
  def initialize(from:, to:)
    @from = from
    @to = to
  end

  def rows
    Order.where(created_at: @from..@to).map do |order|
      {
        id: order.id,
        customer: order.customer.name,
        items: order.line_items.count,
        total: order.line_items.sum(:amount)
      }
    end
  end
end
