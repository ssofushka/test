import random

with open("C:/Users/surod/OneDrive/Рабочий стол/Новая папка/1.txt", "r", encoding="utf-8") as file:
    quote = file.read()

words = quote.split()

prwords = []
for word in words:
    if len(word) > 2:
        start = word[0]
        if word[-1].isalpha():
            end = word[-1]
            end1 = ''
            middle = list(word[1:-1])
        else:
            end = word[-2]
            end1 = word[-1]
            middle = list(word[1:-2])
        random.shuffle(middle)
        prword = start + ''.join(middle) + end + end1
        prwords.append(prword)
    else:
        prwords.append(word)

prquote = ' '.join(prwords)

with open("c:/Users/surod/Documents/end.txt", "w", encoding="utf-8") as new_file:
    new_file.write(prquote)
