class InvoicesController < ApplicationController
  before_action :authenticate_user!
  before_action :set_invoice, only: %i[show destroy]

  def index
    @invoices = current_user.invoices.includes(:line_items).order(created_at: :desc)
  end

  def show; end

  def destroy
    @invoice.destroy!
    redirect_to invoices_path, notice: "Invoice deleted"
  end

  private

  def set_invoice
    @invoice = current_user.invoices.find(params[:id])
  end
end
