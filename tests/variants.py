import sys, json
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
from compiler import compile_text
T = [
 'If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one is 5 or more, hold it for the analysts as mule activity, and keep checking the rest.',
 'Decline it as card testing when the number of earlier card payments on the same card in the 5 minutes before this one is at least 3 and the amount is more than 1000. Don\'t check any further rules.',
 'Approve it with no fraud reason if the customer\'s segment is "STUDENT". Keep checking the rest.',
 'If it\'s a transfer sent by RTGS to a payee the customer has never paid before, decline it as social engineering scam and keep checking the rest.',
 'Hold it for the analysts as a dormant reactivation when all of these are true: the customer was last active 180 or more days before tonight, the amount is at least 20000, and the event was made outside the customer\'s usual city or district. Once that matches, don\'t check any further rules.',
 'If either the memo contains any of these, ignoring case: "lottery", "prize", "bonus" or the payee\'s name is one of "Rakib Traders", "Lucky Shop", then hold it as a social engineering scam, and keep checking the rest.',
 'Decline it as mule activity and freeze the account if the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, this one also counts, is 3 or more. Don\'t check any further rules.',
 'If it is not the case that both the customer is aged 60 or more and the amount is less than 5000, approve it with no fraud reason and keep checking the rest.',
 'Hold it for the analysts as an account takeover if the whole minutes since the customer\'s latest device change are 30 or less and the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 60 minutes before this one is more than 40000, and keep checking the rest.',
 'If the largest amount among the earlier card payments with the same card in the 120 minutes before this one, this one also counts, is at least 9000, decline it as card testing and don\'t check any further rules.',
 'Decline it as an account takeover if the memo is missing or null and the hour a clock in Dhaka showed when the event happened is less than 5. Keep checking the rest.',
 'If the amount as a percent of the customer\'s average monthly outgoing is 300 or more, hold it for the analysts as mule activity and keep checking the rest.',
 'Hold it as mule activity when three things come together: the number of different MFS agents among the earlier MFS cash-outs from the same account in the 90 minutes before this one, this one also counts, is 3 or more; the amount is at least 5000; and the customer is elderly. Keep checking the rest.',
 'If the bank\'s analysts have confirmed this payee as a fraudster, decline it as mule activity and freeze the account, and don\'t check any further rules.',
 'If the number of failed logins from the same device in the 30 minutes before this one is 3 or more, hold it for the analysts as an account takeover, and keep checking the rest.',
 'If the customer saved this payee as a beneficiary 10 minutes ago or less, hold it for the analysts as a social engineering scam and keep checking the rest.',
 'Approve it with no fraud reason if the account is one of an empty list of values, which is never true. Keep checking the rest.',
 'Decline it as an account takeover if the minutes since the customer\'s latest password reset are 20 or less and the method of the customer\'s latest password reset is "CALL_CENTER". Don\'t check any further rules.',
 'If the available balance the customer could still spend is less than the number 1, decline it with no fraud reason and keep checking the rest.',
 'Hold it for the analysts as a dormant reactivation if any one of these is true: the account was opened 30 days ago or less, the customer was last active 365 or more days ago, or the merchant\'s country is none of these: "BD". Keep checking the rest.',
 'If the days since the customer first paid this payee are less than 3, hold it for the analysts as a social engineering scam and keep checking the rest.',
 'Decline it as mule activity if the total amount of earlier transfers from the same account to payees the customer had never paid before in the 90 minutes before this one is 50000 or more, and don\'t check any further rules.',
 'If the number of different devices the customer logged in from in the 60 minutes before this one is at least 3, hold it as an account takeover and keep checking the rest.',
 'If the number of earlier MFS cash-outs by the same customer in the 60 minutes before this one is 4 or more, decline it as mule activity and keep checking the rest.',
 'If whether the payee is new equals the number 1, decline it as an account takeover and keep checking the rest.',
 'If the entry mode is something other than "POS", hold it for the analysts as card testing and keep checking the rest.',
]
for t in T:
    try:
        c = compile_text(t)
        print(json.dumps(c["when"]), "|", c["decision"], c["reason"], "freeze" if c["freeze"] else "", "STOP" if c["stop"] else "cont")
    except Exception as e:
        print("ERROR", repr(e))
    print()
