class Order < ApplicationRecord
  belongs_to :user
  belongs_to :customer
  has_many :line_items

  enum :status, { pending: 0, paid: 1, cancelled: 2 }
end
